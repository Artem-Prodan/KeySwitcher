"""Read and revalidate a single editable UI Automation selection.
Create and use the reader on the same COM-initialized thread.
"""
from dataclasses import dataclass, field

from system.unicode_input import normalize_line_endings

MAX_DOCUMENT_UNITS = 65536


def bounded_text(text_range):
    text = text_range.GetText(MAX_DOCUMENT_UNITS + 1)
    if text is None or len(text.encode("utf-16-le")) // 2 > MAX_DOCUMENT_UNITS:
        raise UnsafeSelection("Document exceeds verification limit.")
    return normalize_line_endings(text)


class SelectionUnavailable(RuntimeError):
    pass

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

    def read(self):
        element = self.automation.GetFocusedElement()
        if not element:
            raise UnsafeSelection('No focused element.')
        if element.CurrentIsPassword or not element.CurrentIsEnabled or not element.CurrentHasKeyboardFocus:
            raise UnsafeSelection('Focused element is not eligible.')
        pattern = element.GetCurrentPattern(self.api.UIA_TextPatternId)
        if not pattern:
            raise SelectionUnavailable('TextPattern unavailable.')
        ranges = pattern.QueryInterface(self.api.IUIAutomationTextPattern).GetSelection()
        if not ranges or ranges.Length == 0:
            raise SelectionUnavailable('No exposed selection.')
        if ranges.Length != 1:
            raise UnsafeSelection('Multiple selected ranges.')
        text_range = ranges.GetElement(0)
        text = text_range.GetText(4097)
        if not text:
            # Chromium's native edit context does not reliably expose text ranges.
            if element.CurrentClassName == 'native-edit-context':
                raise SelectionUnavailable('Text is not exposed by native-edit-context.')
            if text_range.CompareEndpoints(0, text_range, 1) == 0:
                raise SelectionUnavailable('Selection is empty (caret only).')
            raise SelectionUnavailable('Non-empty range returned no text.')
        if len(text) > 4096:
            raise UnsafeSelection('Selection exceeds limit.')
        readonly = text_range.GetAttributeValue(self.api.UIA_IsReadOnlyAttributeId)
        if readonly is not False and not (type(readonly) is int and readonly == 0):
            raise UnsafeSelection('Selection is read-only or editability is unknown.')
        return Selection(element, text_range.Clone(), text)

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

    def select_character(self, selection):
        """Select only the verified character; never type over an unknown range."""
        selection.text_range.Select()
        self.revalidate(selection)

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

    def revalidate(self, original):
        current = self.read()
        if not self.automation.CompareElements(original.element, current.element):
            raise UnsafeSelection('Focused element changed.')
        if original.text != current.text or not original.text_range.Compare(current.text_range):
            raise UnsafeSelection('Selection changed.')
