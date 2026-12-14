from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest

from services.direct_conversion import try_direct_conversion, DirectOutcome
from services.conversion import convert_selection, ConversionStatus
from system.ui_automation import SelectionUnavailable, UnsafeSelection
from system.unicode_input import UnicodeInputError, InputVerificationError


@pytest.fixture
def reader():
    obj = Mock()
    element = SimpleNamespace(CurrentIsPassword=False, CurrentIsEnabled=True,
                              CurrentHasKeyboardFocus=True, CurrentClassName='RichEditD2DPT')
    obj.automation.GetFocusedElement.return_value = element
    obj.automation.CompareElements.return_value = True
    obj.read.return_value = SimpleNamespace(element=element, text='ghbdtn')
    obj.document_context.return_value = ('before ', ' after')
    obj.document_text.return_value = 'before ghbdtn after'
    current = {}

    def find_character(element, prefix, old, suffix):
        assert obj.document_text.return_value == prefix + old + suffix
        return SimpleNamespace(element=element, text=old, prefix=prefix, suffix=suffix)

    def select_character(character):
        current['character'] = character

    def apply_input(events):
        char = chr(events[0].ki.wScan)
        selection = current['character']
        prefix = selection.prefix + char
        obj.document_text.return_value = prefix + selection.suffix
        obj.caret_prefix.return_value = prefix
        return len(events)

    obj.character_range.side_effect = find_character
    obj.select_character.side_effect = select_character
    with patch('services.direct_conversion.SelectionReader.create', return_value=obj), \
         patch('services.direct_conversion.win32gui.GetForegroundWindow', return_value=100), \
         patch('services.direct_conversion.send_unicode_inputs') as send, \
         patch('services.direct_conversion.wait_for_edit') as acknowledge:
        send.side_effect = apply_input
        yield obj, element, send, acknowledge


def test_direct_input(reader):
    obj, _, send, acknowledge = reader
    outcome = try_direct_conversion('en', 'ru', 100)
    assert outcome.status == 'input_verified'
    assert obj.select_character.call_count == 6
    assert obj.document_text.return_value == "before привет after"
    assert send.call_count == 6
    assert all(len(call.args[0]) == 2 for call in send.call_args_list)
    assert acknowledge.call_args.args[-2:] == ('before привет after', 'before привет')


def test_unexposed_browser_selection(reader):
    obj, element, send, acknowledge = reader
    element.CurrentClassName = 'native-edit-context'
    obj.read.side_effect = SelectionUnavailable()
    outcome = try_direct_conversion('en', 'ru', 100)
    assert outcome.status == 'fallback'
    outcome.fallback_guard()
    send.assert_not_called()


def test_password_never_falls_back(reader):
    _, element, send, acknowledge = reader
    element.CurrentIsPassword = True
    with pytest.raises(UnsafeSelection):
        try_direct_conversion('en', 'ru', 100)
    send.assert_not_called()


def test_changed_selection_never_sends(reader):
    obj, _, send, acknowledge = reader
    obj.revalidate.side_effect = UnsafeSelection()
    with pytest.raises(UnsafeSelection):
        try_direct_conversion('en', 'ru', 100)
    send.assert_not_called()


def test_no_selection_in_notepad(reader):
    obj, _, send, acknowledge = reader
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


def test_unacknowledged_character_stops_input(reader):
    obj, element, send, acknowledge = reader
    acknowledge.side_effect = InputVerificationError()
    with pytest.raises(InputVerificationError):
        try_direct_conversion('en', 'ru', 100)
    send.assert_called_once()
    assert obj.document_text.return_value == 'before пhbdtn after'
    assert obj.select_character.call_count == 1


def test_multiline_notepad_uses_direct_input(reader):
    obj, element, send, acknowledge = reader
    obj.read.return_value.text = 'ghbdtn\r\n\r\nvbh'
    obj.document_text.return_value = 'before ghbdtn\n\nvbh after'
    outcome = try_direct_conversion('en', 'ru', 100)
    assert outcome.status == 'input_verified'
    assert send.call_count == 9
    assert acknowledge.call_args.args[-2:] == ('before привет\n\nмир after', 'before привет\n\nмир')
    assert all(c.args[0][0].ki.wVk == 0 for c in send.call_args_list)
    assert obj.document_text.return_value == 'before привет\n\nмир after'


def test_unchanged_characters_are_not_replaced(reader):
    obj, _, send, _ = reader
    obj.read.return_value.text = 'оriginal test text'
    obj.document_text.return_value = 'before оriginal test text after'
    assert try_direct_conversion('en', 'ru', 100).status == 'input_verified'
    assert obj.document_text.return_value == 'before окшпштфд еуые еуче after'
    assert send.call_count == 15


def test_multiline_failure_preserves_remaining_text(reader):
    obj, _, send, acknowledge = reader
    obj.read.return_value.text = 'ghbdtn\r\n\r\nvbh'
    obj.document_text.return_value = 'before ghbdtn\n\nvbh after'
    acknowledge.side_effect = InputVerificationError()
    with pytest.raises(InputVerificationError):
        try_direct_conversion('en', 'ru', 100)
    assert obj.document_text.return_value == 'before пhbdtn\n\nvbh after'
    send.assert_called_once()


def test_unverified_character_range_never_sends(reader):
    obj, _, send, _ = reader
    obj.character_range.side_effect = UnsafeSelection('Unverified boundaries.')
    with pytest.raises(UnsafeSelection):
        try_direct_conversion('en', 'ru', 100)
    send.assert_not_called()
    obj.select_character.assert_not_called()


def test_changed_caret_stops_next_character(reader):
    obj, _, send, acknowledge = reader
    def move_caret(*args):
        obj.caret_prefix.return_value = 'unexpected position'
    acknowledge.side_effect = move_caret
    with pytest.raises(InputVerificationError):
        try_direct_conversion('en', 'ru', 100)
    send.assert_called_once()



def test_wait_for_edit_requires_text_and_caret():
    from services.direct_conversion import wait_for_edit
    obj = Mock()
    obj.document_text.side_effect = ['old', 'expected', 'expected']
    obj.caret_prefix.side_effect = ['wrong', 'prefix']
    with patch('services.direct_conversion.time.sleep'):
        wait_for_edit(obj, object(), Mock(), 'expected', 'prefix')
    assert obj.document_text.call_count == 3


def test_wait_for_edit_times_out_without_acknowledgment():
    from services.direct_conversion import wait_for_edit
    obj = Mock()
    obj.document_text.return_value = 'incorrect'
    with patch('services.direct_conversion.ACK_TIMEOUT', 0):
        with pytest.raises(InputVerificationError):
            wait_for_edit(obj, object(), Mock(), 'expected', 'prefix')



def test_reverse_multiline_preserves_blank_lines(reader):
    obj, _, send, _ = reader
    obj.read.return_value.text = "привет\r\n\r\nмир"
    obj.document_text.return_value = "before привет\n\nмир after"
    assert try_direct_conversion("ru", "en", 100).status == "input_verified"
    assert obj.document_text.return_value == "before ghbdtn\n\nvbh after"
    assert send.call_count == 9
