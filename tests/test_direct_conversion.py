from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest

from services.direct_conversion import try_direct_conversion, DirectOutcome
from services.conversion import convert_selection, ConversionStatus
from system.ui_automation import SelectionUnavailable, UnsafeSelection
from system.unicode_input import UnicodeInputError


@pytest.fixture
def reader():
    obj = Mock()
    element = SimpleNamespace(CurrentIsPassword=False, CurrentIsEnabled=True,
                              CurrentHasKeyboardFocus=True, CurrentClassName='RichEditD2DPT')
    obj.automation.GetFocusedElement.return_value = element
    obj.automation.CompareElements.return_value = True
    obj.read.return_value = SimpleNamespace(element=element, text='ghbdtn')
    with patch('services.direct_conversion.SelectionReader.create', return_value=obj), \
         patch('services.direct_conversion.win32gui.GetForegroundWindow', return_value=100), \
         patch('services.direct_conversion.send_unicode_inputs') as send:
        yield obj, element, send


def test_direct_input(reader):
    obj, _, send = reader
    outcome = try_direct_conversion('en', 'ru', 100)
    assert outcome.status == 'input_submitted'
    obj.revalidate.assert_called_once()
    assert len(send.call_args.args[0]) == 12


def test_unexposed_browser_selection(reader):
    obj, element, send = reader
    element.CurrentClassName = 'native-edit-context'
    obj.read.side_effect = SelectionUnavailable()
    outcome = try_direct_conversion('en', 'ru', 100)
    assert outcome.status == 'fallback'
    outcome.fallback_guard()
    send.assert_not_called()


def test_password_never_falls_back(reader):
    _, element, send = reader
    element.CurrentIsPassword = True
    with pytest.raises(UnsafeSelection):
        try_direct_conversion('en', 'ru', 100)
    send.assert_not_called()


def test_changed_selection_never_sends(reader):
    obj, _, send = reader
    obj.revalidate.side_effect = UnsafeSelection()
    with pytest.raises(UnsafeSelection):
        try_direct_conversion('en', 'ru', 100)
    send.assert_not_called()


def test_no_selection_in_notepad(reader):
    obj, _, send = reader
    obj.read.side_effect = SelectionUnavailable()
    assert try_direct_conversion('en', 'ru', 100).status == 'no_text'
    send.assert_not_called()


@pytest.mark.parametrize('outcome, status', [
    (DirectOutcome('input_submitted', 'Submitted.'), ConversionStatus.INPUT_SUBMITTED),
    (UnsafeSelection(), ConversionStatus.UNSAFE_SELECTION),
    (UnicodeInputError(), ConversionStatus.INPUT_FAILED),
])
def test_no_clipboard_after_direct_outcome(outcome, status):
    with patch('services.conversion.win32gui.GetForegroundWindow', return_value=100), \
         patch('services.conversion.try_direct_conversion') as direct, \
         patch('services.conversion.perform_conversion') as clipboard:
        if isinstance(outcome, Exception):
            direct.side_effect = outcome
        else:
            direct.return_value = outcome
        assert convert_selection('en', 'ru').status == status
        clipboard.assert_not_called()


def test_fallback_passes_focus_guard():
    guard = Mock()
    with patch('services.conversion.win32gui.GetForegroundWindow', return_value=100), \
         patch('services.conversion.try_direct_conversion', return_value=DirectOutcome('fallback', '', guard)), \
         patch('services.conversion.perform_conversion') as clipboard:
        convert_selection('en', 'ru')
        assert clipboard.call_args.kwargs['fallback_guard'] is guard
        assert clipboard.call_args.kwargs['expected_window'] == 100


def test_changed_window_before_direct_attempt():
    with patch('services.conversion.win32gui.GetForegroundWindow', return_value=200), \
         patch('services.conversion.try_direct_conversion') as direct:
        assert convert_selection('en', 'ru', expected_window=100).status == ConversionStatus.WINDOW_CHANGED
        direct.assert_not_called()
