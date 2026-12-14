"""Prepare direct input or an explicitly supported clipboard fallback."""
from dataclasses import dataclass
from typing import Callable
import time

import win32gui

from core.converter import convert_text
from system.ui_automation import SelectionReader, SelectionUnavailable, UnsafeSelection
from system.unicode_input import (
    build_unicode_inputs, send_unicode_inputs, normalize_line_endings,
    InputVerificationError,
)


@dataclass(frozen=True)
class DirectOutcome:
    status: str
    message: str
    fallback_guard: Callable[[], None] | None = None


ACK_TIMEOUT = 0.75
ACK_POLL_INTERVAL = 0.02


def wait_for_edit(reader, element, guard, expected_document, expected_prefix):
    """Do not submit the next character until the editor acknowledges this one."""
    deadline = time.monotonic() + ACK_TIMEOUT
    while True:
        guard()
        if (reader.document_text(element) == expected_document
                and reader.caret_prefix(element) == expected_prefix):
            return
        if time.monotonic() >= deadline:
            raise InputVerificationError("Editor did not acknowledge input.")
        time.sleep(ACK_POLL_INTERVAL)


def try_direct_conversion(source, target, window):
    reader = SelectionReader.create()
    element = reader.automation.GetFocusedElement()
    if not element or element.CurrentIsPassword or not element.CurrentIsEnabled or not element.CurrentHasKeyboardFocus:
        raise UnsafeSelection('Focused element is not eligible.')
    control_class = element.CurrentClassName

    def guard():
        if win32gui.GetForegroundWindow() != window:
            raise UnsafeSelection('Active window changed.')
        current = reader.automation.GetFocusedElement()
        if (not current or not reader.automation.CompareElements(element, current)
                or current.CurrentIsPassword or not current.CurrentIsEnabled
                or not current.CurrentHasKeyboardFocus):
            raise UnsafeSelection('Focused element changed or is not eligible.')

    guard()
    try:
        selection = reader.read()
    except SelectionUnavailable as error:
        if control_class == 'native-edit-context':
            return DirectOutcome('fallback', 'Selection is not exposed.', guard)
        return DirectOutcome('no_text', f'No exposed selected text. {error} (control: {control_class}).')

    if not reader.automation.CompareElements(element, selection.element):
        raise UnsafeSelection('Focused element changed.')
    converted = convert_text(selection.text, source, target)
    if converted == selection.text:
        return DirectOutcome('unchanged_text', 'Selected text does not require conversion.')
    # Limit direct input to the editor control verified by manual tests.
    if control_class != 'RichEditD2DPT':
        return DirectOutcome('fallback', 'Direct input not validated for this control.', guard)
    # Layout conversion is a one-to-one mapping. Keep line endings, spaces,
    # unchanged characters and the rest of the selection in place.
    original = normalize_line_endings(selection.text)
    converted = normalize_line_endings(converted)
    if len(original) != len(converted):
        raise UnsafeSelection("Conversion changes the number of characters.")
    try:
        steps = [(index, old, new, build_unicode_inputs(new))
                 for index, (old, new) in enumerate(zip(original, converted))
                 if old != new]
    except ValueError as error:
        raise UnsafeSelection("Selection is outside direct input limits.") from error
    before, after = reader.document_context(selection)
    original_document = before + original + after
    reader.revalidate(selection)
    guard()
    if reader.document_text(element) != original_document:
        raise UnsafeSelection('Document changed before input.')
    reader.revalidate(selection)
    guard()

    current = original
    previous_caret = None
    submitted = 0
    for index, old, new, events in steps:
        try:
            guard()
            if reader.document_text(element) != before + current + after:
                raise UnsafeSelection("Document changed during conversion.")
            if previous_caret is not None and reader.caret_prefix(element) != previous_caret:
                raise UnsafeSelection("Caret moved during conversion.")
            prefix = before + current[:index]
            suffix = current[index + 1:] + after
            character = reader.character_range(element, prefix, old, suffix)
            guard()
            # Detect focus/selection changes while the character range was located.
            if previous_caret is None:
                reader.revalidate(selection)
            elif reader.caret_prefix(element) != previous_caret:
                raise UnsafeSelection("Caret moved before character selection.")
            reader.select_character(character)
            guard()
            if reader.document_text(element) != prefix + old + suffix:
                raise UnsafeSelection("Document changed before character input.")
            reader.revalidate(character)
            guard()
            # Only one character is selected here. The rest of the original
            # text survives even if SendInput or the acknowledgement fails.
            submitted += 1
            send_unicode_inputs(events)
            current = current[:index] + new + current[index + 1:]
            previous_caret = prefix + new
            wait_for_edit(reader, element, guard, before + current + after, previous_caret)
        except Exception as error:
            if submitted == 0 and isinstance(error, UnsafeSelection):
                raise
            raise InputVerificationError(
                f"Direct input stopped at character {index + 1}; check the document."
            ) from error
    return DirectOutcome('input_verified', 'Direct Unicode conversion verified by the editor.')
