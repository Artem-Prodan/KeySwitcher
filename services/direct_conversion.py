"""Prepare direct input or an explicitly supported clipboard fallback."""
from dataclasses import dataclass
from typing import Callable

import win32gui

from core.converter import convert_text
from system.ui_automation import SelectionReader, SelectionUnavailable, UnsafeSelection
from system.unicode_input import build_unicode_inputs, send_unicode_inputs


@dataclass(frozen=True)
class DirectOutcome:
    status: str
    message: str
    fallback_guard: Callable[[], None] | None = None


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
    except SelectionUnavailable:
        if control_class == 'native-edit-context':
            return DirectOutcome('fallback', 'Selection is not exposed.', guard)
        return DirectOutcome('no_text', 'No exposed selected text.')

    if not reader.automation.CompareElements(element, selection.element):
        raise UnsafeSelection('Focused element changed.')
    converted = convert_text(selection.text, source, target)
    if converted == selection.text:
        return DirectOutcome('unchanged_text', 'Selected text does not require conversion.')
    # Limit direct input to the editor control verified by manual tests.
    if control_class != 'RichEditD2DPT':
        return DirectOutcome('fallback', 'Direct input not validated for this control.', guard)
    try:
        events = build_unicode_inputs(converted)
    except ValueError:
        return DirectOutcome('fallback', 'Selection is outside direct input limits.', guard)
    reader.revalidate(selection)
    guard()
    # No fallback is permitted after this call, including on exceptions.
    send_unicode_inputs(events)
    return DirectOutcome('input_submitted', 'Direct Unicode input submitted; editor result not verified.')
