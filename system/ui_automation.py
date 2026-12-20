"""Read and revalidate a single editable UI Automation selection.
Create and use the reader on the same COM-initialized thread.
"""
from dataclasses import dataclass, field

from system.unicode_input import normalize_line_endings

MAX_DOCUMENT_UNITS = 65536
MAX_SELECTION_UNITS = 4096
MAX_PARENT_DEPTH = 6
EDIT_CONTROL = 50004
DOCUMENT_CONTROL = 50030


def bounded_text(text_range):
    text = text_range.GetText(MAX_DOCUMENT_UNITS + 1)
    if text is None or len(text.encode("utf-16-le")) // 2 > MAX_DOCUMENT_UNITS:
        raise UnsafeSelection("Document exceeds verification limit.")
    return normalize_line_endings(text)


class SelectionUnavailable(RuntimeError):
    pass

class NoSelection(SelectionUnavailable):
    """The provider explicitly reports a collapsed selection."""


class UnsafeSelection(RuntimeError):
    pass

@dataclass(frozen=True)
class Selection:
    element: object = field(repr=False)
    text_range: object = field(repr=False)
    text: str = field(repr=False)

class SelectionReader:
    def __init__(self, automation, api):
        self.automation = automation
        self.api = api

    @classmethod
    def create(cls):
        from comtypes.client import CreateObject, GetModule
        GetModule('UIAutomationCore.dll')
        from comtypes.gen import UIAutomationClient as UIA
        return cls(CreateObject(UIA.CUIAutomation, interface=UIA.IUIAutomation), UIA)

    def _eligible(self, element, *, focused=False):
        if (not element or element.CurrentIsPassword or not element.CurrentIsEnabled
                or (focused and not element.CurrentHasKeyboardFocus)):
            raise UnsafeSelection('Text element is not eligible.')

    def _parents(self, focus):
        """Walk only a small, same-process chain; never search the whole page."""
        walker = self.automation.RawViewWalker
        current = focus
        for _ in range(MAX_PARENT_DEPTH):
            parent = walker.GetParentElement(current)
            if not parent or parent.CurrentProcessId != focus.CurrentProcessId:
                break
            self._eligible(parent)
            yield parent
            current = parent

    def validate_provider(self, focus, provider):
        """A provider must be the focus itself or its verified edit ancestor."""
        self._eligible(focus, focused=True)
        self._eligible(provider)
        if self.automation.CompareElements(focus, provider):
            return
        if (focus.CurrentClassName != 'native-edit-context'
                or provider.CurrentControlType != EDIT_CONTROL):
            raise UnsafeSelection('Text provider is not the focused editor.')
        if not any(self.automation.CompareElements(parent, provider)
                   for parent in self._parents(focus)):
            raise UnsafeSelection('Focused editor ancestry changed.')

    def _allowed_control(self, element, focus):
        return element.CurrentControlType in (EDIT_CONTROL, DOCUMENT_CONTROL)

    def _read_from(self, element, focus):
        self.validate_provider(focus, element)
        if not self._allowed_control(element, focus):
            raise UnsafeSelection('Focused control is not a text editor.')
        pattern = element.GetCurrentPattern(self.api.UIA_TextPatternId)
        if not pattern:
            raise SelectionUnavailable('TextPattern unavailable.')
        ranges = pattern.QueryInterface(self.api.IUIAutomationTextPattern).GetSelection()
        if not ranges or ranges.Length == 0:
            raise SelectionUnavailable('No exposed selection.')
        if ranges.Length != 1:
            raise UnsafeSelection('Multiple selected ranges.')
        text_range = ranges.GetElement(0)
        if not text_range:
            raise SelectionUnavailable('Text range unavailable.')
        collapsed = text_range.CompareEndpoints(0, text_range, 1) == 0
        if collapsed:
            if element.CurrentClassName == 'native-edit-context':
                raise SelectionUnavailable('Native edit context does not expose a range.')
            raise NoSelection('Selection is empty (caret only).')
        readonly = text_range.GetAttributeValue(self.api.UIA_IsReadOnlyAttributeId)
        if readonly is not False and not (type(readonly) is int and readonly == 0):
            raise UnsafeSelection('Selection is read-only or editability is unknown.')
        # For an ancestor, reject a selection associated with another child.
        if not self.automation.CompareElements(element, focus):
            enclosing = text_range.GetEnclosingElement()
            if not enclosing or not (
                self.automation.CompareElements(enclosing, element)
                or self.automation.CompareElements(enclosing, focus)
            ):
                raise UnsafeSelection('Ancestor selection belongs to another element.')
        text = text_range.GetText(MAX_SELECTION_UNITS + 1)
        if not text:
            raise SelectionUnavailable('Non-empty range returned no text.')
        if len(text.encode('utf-16-le')) // 2 > MAX_SELECTION_UNITS:
            raise UnsafeSelection('Selection exceeds limit.')
        return Selection(element, text_range.Clone(), text)

    def read(self, focus=None):
        if focus is None:
            focus = self.automation.GetFocusedElement()
        self._eligible(focus, focused=True)
        try:
            return self._read_from(focus, focus)
        except NoSelection:
            raise
        except SelectionUnavailable:
            if focus.CurrentClassName != 'native-edit-context':
                raise
        # A Chromium/Electron auxiliary input element may have an editable
        # ancestor with a real selection. Never use a page/document ancestor.
        for parent in self._parents(focus):
            if parent.CurrentControlType in (DOCUMENT_CONTROL, 50032):  # Document, Window
                break
            if parent.CurrentControlType == EDIT_CONTROL:
                try:
                    return self._read_from(parent, focus)
                except NoSelection:
                    raise
                except SelectionUnavailable:
                    # Do not keep looking once the nearest edit provider is found.
                    break
        raise SelectionUnavailable('No usable selection exposed by the focused editor.')

    def document_range(self, element):
        pattern = element.GetCurrentPattern(self.api.UIA_TextPatternId)
        if not pattern:
            raise UnsafeSelection("TextPattern is no longer available.")
        return pattern.QueryInterface(self.api.IUIAutomationTextPattern).DocumentRange

    def document_context(self, selection):
        """Obtain the exact document prefix and suffix around this range."""
        doc = self.document_range(selection.element)
        original = bounded_text(doc)
        prefix = doc.Clone()
        suffix = doc.Clone()
        # TextPatternRangeEndpoint_Start = 0, End = 1.
        prefix.MoveEndpointByRange(1, selection.text_range, 0)
        suffix.MoveEndpointByRange(0, selection.text_range, 1)
        before, after = bounded_text(prefix), bounded_text(suffix)
        if before + normalize_line_endings(selection.text) + after != original:
            raise UnsafeSelection("Selection boundaries cannot be verified.")
        return before, after

    def character_range(self, element, before, character, after):
        """Find one exact character without changing the editor selection.

        UIA character units need not equal Python code points. Try common
        offsets, then search by the length of the exposed document prefix.
        Every candidate must match the complete expected context.
        """
        doc = self.document_range(element)
        if bounded_text(doc) != before + character + after:
            raise UnsafeSelection("Document changed before selecting a character.")

        def prefix_at(offset):
            prefix = doc.Clone()
            prefix.MoveEndpointByRange(1, doc, 0)
            moved = prefix.MoveEndpointByUnit(1, 0, offset) if offset else 0
            return prefix, bounded_text(prefix), moved

        def exact_range(prefix, text):
            if text != before:
                return None
            candidate = prefix.Clone()
            candidate.MoveEndpointByRange(0, prefix, 1)
            if candidate.MoveEndpointByUnit(1, 0, 1) != 1:
                return None
            raw = candidate.GetText(8)
            if raw != character:
                return None
            selected = Selection(element, candidate, raw)
            if self.document_context(selected) != (before, after):
                return None
            readonly = candidate.GetAttributeValue(self.api.UIA_IsReadOnlyAttributeId)
            if readonly is not False and not (type(readonly) is int and readonly == 0):
                raise UnsafeSelection("Character is not editable.")
            return selected

        expanded = before.replace("\n", "\r\n")
        offsets = dict.fromkeys((len(before), len(before.encode("utf-16-le")) // 2,
                                 len(expanded), len(expanded.encode("utf-16-le")) // 2))
        for offset in offsets:
            prefix, text, _ = prefix_at(offset)
            result = exact_range(prefix, text)
            if result is not None:
                return result

        # Some providers use grapheme clusters or count line endings differently.
        # Do not assume a unit count without checking its actual text.
        low, high = 0, MAX_DOCUMENT_UNITS
        while low <= high:
            offset = (low + high) // 2
            prefix, text, moved = prefix_at(offset)
            if len(text) < len(before):
                if moved < offset:
                    break
                low = offset + 1
            elif len(text) > len(before):
                high = offset - 1
            else:
                for nearby in (offset, offset - 1, offset + 1):
                    if nearby < 0:
                        continue
                    candidate, exposed, _ = prefix_at(nearby)
                    result = exact_range(candidate, exposed)
                    if result is not None:
                        return result
                break
        raise UnsafeSelection("Exact character boundaries could not be verified.")

    def verified_span(self, element, before, text, after):
        """Find a non-empty single-line span using two verified character boundaries."""
        if not text or len(text) > 256 or any(c in text for c in ('\r', '\n', '\t')):
            raise UnsafeSelection('Unsupported text span.')
        first = self.character_range(element, before, text[0], text[1:] + after)
        last = self.character_range(element, before + text[:-1], text[-1], after)
        candidate = first.text_range.Clone()
        candidate.MoveEndpointByRange(1, last.text_range, 1)
        if candidate.GetText(MAX_SELECTION_UNITS + 1) != text:
            raise UnsafeSelection('Exact span boundaries could not be verified.')
        readonly = candidate.GetAttributeValue(self.api.UIA_IsReadOnlyAttributeId)
        if readonly is not False and not (type(readonly) is int and readonly == 0):
            raise UnsafeSelection('Text span is not editable.')
        selected = Selection(element, candidate, text)
        if self.document_context(selected) != (before, after):
            raise UnsafeSelection('Text span context could not be verified.')
        return selected

    def select_character(self, selection, *, expected_context=None):
        """Select only a verified range; never type over an unknown range."""
        selection.text_range.Select()
        self.revalidate(selection, expected_context=expected_context)

    def document_text(self, element):
        return bounded_text(self.document_range(element))

    def caret_prefix(self, element):
        """Return the text before a collapsed selection, or None if not collapsed."""
        pattern = element.GetCurrentPattern(self.api.UIA_TextPatternId)
        if not pattern:
            raise UnsafeSelection("TextPattern is no longer available.")
        pattern = pattern.QueryInterface(self.api.IUIAutomationTextPattern)
        ranges = pattern.GetSelection()
        if not ranges or ranges.Length != 1:
            return None
        caret = ranges.GetElement(0)
        if caret.CompareEndpoints(0, caret, 1) != 0:
            return None
        prefix = pattern.DocumentRange.Clone()
        prefix.MoveEndpointByRange(1, caret, 0)
        return bounded_text(prefix)

    def revalidate(self, original, *, expected_context=None):
        focus = self.automation.GetFocusedElement()
        current = self._read_from(original.element, focus)
        if not self.automation.CompareElements(original.element, current.element):
            raise UnsafeSelection('Focused element changed.')
        if original.text != current.text or not original.text_range.Compare(current.text_range):
            raise UnsafeSelection('Selection changed.')
        if expected_context is not None and self.document_context(current) != expected_context:
            raise UnsafeSelection('Selection context changed.')
        return current
