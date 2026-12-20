from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest

from services.direct_conversion import try_direct_conversion, DirectOutcome
from services.conversion import convert_selection, ConversionStatus
from system.ui_automation import SelectionUnavailable, NoSelection, UnsafeSelection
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

    def select_character(character, *, expected_context=None):
        assert expected_context == (character.prefix, character.suffix)
        current['character'] = character

    def apply_input(events):
        text = "".join(chr(event.ki.wScan) for event in events[::2])
        selection = current['character']
        prefix = selection.prefix + text
        obj.document_text.return_value = prefix + selection.suffix
        obj.caret_prefix.return_value = prefix
        return len(events)

    obj.character_range.side_effect = find_character
    obj.verified_span.side_effect = find_character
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
    obj.read.side_effect = NoSelection()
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
        convert_selection('en', 'ru', allow_clipboard_fallback=True)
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


def test_generic_provider_is_read_only_until_validated(reader):
    obj, element, send, _ = reader
    element.CurrentClassName = 'ProseMirror'
    assert try_direct_conversion('en', 'ru', 100).status == 'direct_unavailable'
    assert obj.document_text.return_value == 'before ghbdtn after'
    obj.character_range.assert_not_called()
    obj.select_character.assert_not_called()
    send.assert_not_called()


def test_generic_provider_with_verified_boundaries_still_cannot_edit(reader):
    obj, element, send, _ = reader
    element.CurrentClassName = 'OtherEditor'
    assert try_direct_conversion('en', 'ru', 100).status == 'direct_unavailable'
    obj.select_character.assert_not_called()
    send.assert_not_called()


def test_strict_default_never_uses_clipboard():
    with patch('services.conversion.win32gui.GetForegroundWindow', return_value=100), \
         patch('services.conversion.try_direct_conversion', return_value=DirectOutcome('fallback', '', Mock())), \
         patch('services.conversion.perform_conversion') as clipboard:
        result = convert_selection('en', 'ru')
        assert result.status == ConversionStatus.DIRECT_UNAVAILABLE
        clipboard.assert_not_called()


def test_unavailable_generic_editor_does_not_fall_back(reader):
    obj, element, send, _ = reader
    element.CurrentClassName = 'OtherEditor'
    obj.read.side_effect = SelectionUnavailable()
    assert try_direct_conversion('en', 'ru', 100).status == 'direct_unavailable'
    send.assert_not_called()


def test_unvalidated_provider_does_not_fall_back_even_when_opted_in(reader):
    obj, element, send, _ = reader
    element.CurrentClassName = 'OtherEditor'
    with patch('services.conversion.perform_conversion') as clipboard:
        result = convert_selection('en', 'ru', allow_clipboard_fallback=True)
        assert result.status == ConversionStatus.DIRECT_UNAVAILABLE
        clipboard.assert_not_called()
    send.assert_not_called()
    obj.select_character.assert_not_called()


def test_generic_provider_with_too_many_edits_does_not_select(reader):
    obj, element, send, _ = reader
    element.CurrentClassName = 'OtherEditor'
    obj.read.return_value.text = 'a' * 257
    obj.document_text.return_value = 'before ' + 'a' * 257 + ' after'
    assert try_direct_conversion('en', 'ru', 100).status == 'direct_unavailable'
    obj.select_character.assert_not_called()
    send.assert_not_called()


@pytest.mark.parametrize('use_ancestor', [False, True])
def test_unvalidated_provider_cannot_edit_with_real_reader(use_ancestor):
    """Use a mutable simulated UIA provider, not a mocked SelectionReader."""
    from system.ui_automation import SelectionReader

    state = SimpleNamespace(document='START\nghbdtn\n\nvbh\nEND', start=6, end=17)
    editor = Mock()
    editor.CurrentClassName = 'GenericEditor'
    editor.CurrentControlType = 50004
    editor.CurrentProcessId = 7
    editor.CurrentIsPassword = False
    editor.CurrentIsEnabled = True
    editor.CurrentHasKeyboardFocus = not use_ancestor

    class Range:
        def __init__(self, start, end):
            self.start, self.end = start, end

        def Clone(self):
            return Range(self.start, self.end)

        def GetText(self, limit):
            return state.document[self.start:self.end][:limit]

        def GetAttributeValue(self, attribute):
            return False

        def GetEnclosingElement(self):
            return editor

        def Compare(self, other):
            return self.start == other.start and self.end == other.end

        def CompareEndpoints(self, endpoint, other, other_endpoint):
            a = self.start if endpoint == 0 else self.end
            b = other.start if other_endpoint == 0 else other.end
            return (a > b) - (a < b)

        def MoveEndpointByRange(self, endpoint, other, other_endpoint):
            self.move(endpoint, other.start if other_endpoint == 0 else other.end)

        def move(self, endpoint, value):
            if endpoint == 0:
                self.start = value
                self.end = max(self.end, value)
            else:
                self.end = value
                self.start = min(self.start, value)

        def MoveEndpointByUnit(self, endpoint, unit, count):
            old = self.start if endpoint == 0 else self.end
            new = min(len(state.document), max(0, old + count))
            self.move(endpoint, new)
            return new - old

        def Select(self):
            state.start, state.end = self.start, self.end

    class Pattern:
        @property
        def DocumentRange(self):
            return Range(0, len(state.document))

        def GetSelection(self):
            return SimpleNamespace(Length=1, GetElement=lambda _: Range(state.start, state.end))

        def QueryInterface(self, _):
            return self

    editor.GetCurrentPattern.return_value = Pattern()
    focus = editor
    if use_ancestor:
        focus = Mock()
        focus.CurrentClassName = 'native-edit-context'
        focus.CurrentControlType = 50004
        focus.CurrentProcessId = 7
        focus.CurrentIsEnabled = True
        focus.CurrentIsPassword = False
        focus.CurrentHasKeyboardFocus = True
        focus.GetCurrentPattern.return_value = None
    automation = Mock()
    automation.GetFocusedElement.return_value = focus
    automation.CompareElements.side_effect = lambda a, b: a is b
    automation.RawViewWalker.GetParentElement.side_effect = lambda e: editor if use_ancestor and e is focus else None
    reader = SelectionReader(automation, SimpleNamespace(UIA_TextPatternId=1, IUIAutomationTextPattern=object(), UIA_IsReadOnlyAttributeId=2))

    def send(events):
        assert state.end - state.start == 1
        char = chr(events[0].ki.wScan)
        state.document = state.document[:state.start] + char + state.document[state.end:]
        state.start += 1
        state.end = state.start
        return len(events)

    with patch('services.direct_conversion.SelectionReader.create', return_value=reader), \
         patch('services.direct_conversion.win32gui.GetForegroundWindow', return_value=100), \
         patch('services.direct_conversion.send_unicode_inputs', side_effect=send) as input_send, \
         patch('services.conversion.perform_conversion') as clipboard:
        result = convert_selection('en', 'ru')
    assert result.status == ConversionStatus.DIRECT_UNAVAILABLE
    assert state.document == 'START\nghbdtn\n\nvbh\nEND'
    assert (state.start, state.end) == (6, 17)
    input_send.assert_not_called()
    clipboard.assert_not_called()


def test_animation_revalidates_before_input(reader):
    obj, _, send, _ = reader
    with patch('services.direct_conversion.time.sleep') as delay:
        assert try_direct_conversion('en', 'ru', 100, delay_ms=25).status == 'input_verified'
    assert delay.call_count == 6
    assert send.call_count == 6


def test_animation_context_change_stops_before_input(reader):
    obj, _, send, _ = reader
    def interrupt(_):
        obj.revalidate.side_effect = UnsafeSelection('Selection context changed.')
    with patch('services.direct_conversion.time.sleep', side_effect=interrupt):
        with pytest.raises(UnsafeSelection):
            try_direct_conversion('en', 'ru', 100, delay_ms=25)
    send.assert_not_called()


def test_direct_performance_log_contains_only_metrics(reader):
    obj, _, _, _ = reader
    import logging
    logger = logging.getLogger('keyswitcher')
    with patch.object(logger, 'isEnabledFor', return_value=True), patch.object(logger, 'debug') as debug:
        assert try_direct_conversion('en', 'ru', 100).status == 'input_verified'
    args = debug.call_args.args
    assert args[1:4] == ('input_verified', 6, 6)
    assert 'ghbdtn' not in str(args) and 'привет' not in str(args)
    assert all(isinstance(value, float) and value >= 0 for value in args[4:])


def test_omnibox_requires_verified_identity(reader):
    obj, element, send, _ = reader
    element.CurrentClassName = 'OmniboxViewViews'
    element.CurrentControlType = 50004
    element.GetRuntimeId = lambda: [1, 2]
    assert try_direct_conversion('en', 'ru', 100).status == 'direct_unavailable'
    send.assert_not_called()
    with pytest.raises(UnsafeSelection):
        try_direct_conversion('en', 'ru', 100, omnibox_identity=(9, 9))
    send.assert_not_called()
    assert try_direct_conversion('en', 'ru', 100, omnibox_identity=(1, 2)).status == 'input_verified'
    assert send.call_count == 6
    assert obj.character_range.call_count == 12  # all preflight ranges plus live ranges


def test_omnibox_unverified_range_aborts_before_any_write(reader):
    obj, element, send, _ = reader
    element.CurrentClassName = 'OmniboxViewViews'
    element.CurrentControlType = 50004
    element.GetRuntimeId = lambda: [1, 2]
    obj.character_range.side_effect = UnsafeSelection('Unverified range.')
    with pytest.raises(UnsafeSelection):
        try_direct_conversion('en', 'ru', 100, omnibox_identity=(1, 2))
    send.assert_not_called()


def test_omnibox_no_fallback_even_if_configured():
    with patch('services.conversion.win32gui.GetForegroundWindow', return_value=100), \
         patch('services.conversion.try_direct_conversion', return_value=DirectOutcome('fallback', 'Unavailable.')), \
         patch('services.conversion.perform_conversion') as clipboard:
        result = convert_selection('en', 'ru', allow_clipboard_fallback=True, omnibox_identity=(1, 2))
        assert result.status == ConversionStatus.DIRECT_UNAVAILABLE
        clipboard.assert_not_called()


@pytest.mark.parametrize('cls,exe', [
    ('class Ui::InputField::Inner', 'telegram.exe'),
    ('RichEditBox', 'searchapp.exe'),
    ('TextBox', 'explorer.exe'),
])
def test_experimental_profile_preflights_then_edits(reader, cls, exe):
    obj, element, send, _ = reader
    element.CurrentClassName = cls
    element.CurrentControlType = 50004
    with patch('services.direct_conversion.window_executable', return_value=exe):
        assert try_direct_conversion('en', 'ru', 100).status == 'input_verified'
    assert obj.character_range.call_count == 12
    assert send.call_count == 6
    assert obj.document_text.return_value == 'before привет after'


def test_experimental_profile_wrong_process_never_edits(reader):
    obj, element, send, _ = reader
    element.CurrentClassName = 'TextBox'
    element.CurrentControlType = 50004
    with patch('services.direct_conversion.window_executable', return_value='other.exe'):
        assert try_direct_conversion('en', 'ru', 100).status == 'direct_unavailable'
    obj.select_character.assert_not_called()
    send.assert_not_called()


def test_experimental_preflight_failure_never_edits(reader):
    obj, element, send, _ = reader
    element.CurrentClassName = 'RichEditBox'
    element.CurrentControlType = 50004
    obj.character_range.side_effect = UnsafeSelection('Unverified range.')
    with patch('services.direct_conversion.window_executable', return_value='searchapp.exe'), \
         pytest.raises(UnsafeSelection):
        try_direct_conversion('en', 'ru', 100)
    obj.select_character.assert_not_called()
    send.assert_not_called()


def test_experimental_failed_ack_never_falls_back(reader):
    obj, element, send, ack = reader
    element.CurrentClassName = 'class Ui::InputField::Inner'
    element.CurrentControlType = 50004
    ack.side_effect = InputVerificationError('Unverified input.')
    with patch('services.direct_conversion.window_executable', return_value='telegram.exe'), \
         patch('services.conversion.perform_conversion') as clipboard:
        result = convert_selection('en', 'ru', allow_clipboard_fallback=True)
    assert result.status == ConversionStatus.INPUT_FAILED
    assert send.call_count == 1
    clipboard.assert_not_called()


def test_experimental_late_preflight_failure_never_edits(reader):
    obj, element, send, _ = reader
    element.CurrentClassName = 'class Ui::InputField::Inner'
    element.CurrentControlType = 50004
    locate = obj.character_range.side_effect
    def fail_last(*args):
        if obj.character_range.call_count == 6:
            raise UnsafeSelection('Last range unavailable.')
        return locate(*args)
    obj.character_range.side_effect = fail_last
    with patch('services.direct_conversion.window_executable', return_value='telegram.exe'), \
         pytest.raises(UnsafeSelection):
        try_direct_conversion('en', 'ru', 100)
    obj.select_character.assert_not_called()
    send.assert_not_called()


def test_experimental_selection_limit(reader):
    obj, element, send, _ = reader
    element.CurrentClassName = 'class Ui::InputField::Inner'
    element.CurrentControlType = 50004
    obj.read.return_value.text = 'a' * 257
    with patch('services.direct_conversion.window_executable', return_value='telegram.exe'), \
         pytest.raises(UnsafeSelection):
        try_direct_conversion('en', 'ru', 100)
    obj.character_range.assert_not_called()
    send.assert_not_called()


@pytest.mark.parametrize('allow_fallback', [False, True])
def test_discord_unknown_process_is_rejected_before_read_or_write(reader, allow_fallback):
    obj, element, send, _ = reader
    element.CurrentClassName = 'markup_a editor_b slateTextArea_c'
    element.CurrentControlType = 50004
    with patch('services.conversion.perform_conversion') as clipboard, \
         patch('services.direct_conversion.window_executable', return_value='other.exe'):
        result = convert_selection('en', 'ru', allow_clipboard_fallback=allow_fallback)
    assert result.status == ConversionStatus.DIRECT_UNAVAILABLE
    obj.read.assert_not_called()
    obj.select_character.assert_not_called()
    send.assert_not_called()
    clipboard.assert_not_called()


def test_native_edit_route_uses_native_messages_not_uia_textpattern(reader):
    obj, element, send, _ = reader
    element.CurrentClassName = 'Edit'
    with patch('services.direct_conversion.NativeEdit') as native, \
         patch('services.direct_conversion.convert_native_edit', return_value=('input_verified', 'Verified.')) as run:
        result = try_direct_conversion('en', 'ru', 100, delay_ms=50)
        assert result.status == 'input_verified'
        run.assert_called_once_with(native.return_value, 'en', 'ru', 50)
    obj.read.assert_not_called()
    send.assert_not_called()


def test_unverified_native_edit_never_falls_back(reader):
    obj, element, send, _ = reader
    element.CurrentClassName = 'Edit'
    with patch('services.direct_conversion.NativeEdit', side_effect=RuntimeError):
        outcome = try_direct_conversion('en', 'ru', 100)
    assert outcome.status == 'direct_unavailable'
    assert outcome.fallback_guard is None
    obj.read.assert_not_called()
    send.assert_not_called()


def test_native_eligibility_diagnostic_never_falls_back(reader, caplog):
    from system.win32_edit import EditEligibilityError
    obj, element, send, _ = reader
    element.CurrentClassName = 'Edit'
    with patch('services.direct_conversion.NativeEdit',
               side_effect=EditEligibilityError('keyboard-hwnd-mismatch')), \
         patch('services.conversion.perform_conversion') as clipboard:
        outcome = convert_selection('en', 'ru', allow_clipboard_fallback=True)
    assert outcome.status == ConversionStatus.DIRECT_UNAVAILABLE
    assert 'reason=keyboard-hwnd-mismatch' in caplog.text
    obj.read.assert_not_called()
    clipboard.assert_not_called()
    send.assert_not_called()


def test_explorer_rename_uses_verified_native_edit_route(reader):
    obj, element, send, _ = reader
    element.CurrentClassName = 'UIRenameTextElement'
    element.CurrentControlType = 50004
    with patch('services.direct_conversion.window_executable', return_value='explorer.exe'), \
         patch('services.direct_conversion.NativeEdit') as native, \
         patch('services.direct_conversion.convert_native_edit', return_value=('input_verified', 'Verified.')) as run:
        result = try_direct_conversion('en', 'ru', 100, delay_ms=50)
        assert result.status == 'input_verified'
        run.assert_called_once_with(native.return_value, 'en', 'ru', 50)
    obj.read.assert_not_called()
    send.assert_not_called()


@pytest.mark.parametrize('executable, control_type', [('other.exe', 50004), ('explorer.exe', 50003)])
def test_explorer_rename_rejects_unverified_identity(reader, executable, control_type):
    obj, element, send, _ = reader
    element.CurrentClassName = 'UIRenameTextElement'
    element.CurrentControlType = control_type
    with patch('services.direct_conversion.window_executable', return_value=executable), \
         patch('services.direct_conversion.NativeEdit') as native:
        result = try_direct_conversion('en', 'ru', 100)
    assert result.status == 'direct_unavailable'
    assert result.fallback_guard is None
    native.assert_not_called()
    obj.read.assert_not_called()
    send.assert_not_called()


def test_explorer_rename_rejects_non_edit_native_class(reader):
    from system.win32_edit import EditEligibilityError
    obj, element, send, _ = reader
    element.CurrentClassName = 'UIRenameTextElement'
    element.CurrentControlType = 50004
    with patch('services.direct_conversion.window_executable', return_value='explorer.exe'), \
         patch('services.direct_conversion.NativeEdit', side_effect=EditEligibilityError('native-class-mismatch')), \
         patch('services.direct_conversion.convert_native_edit') as run:
        result = try_direct_conversion('en', 'ru', 100)
    assert result.status == 'direct_unavailable'
    assert result.fallback_guard is None
    run.assert_not_called()
    obj.read.assert_not_called()
    send.assert_not_called()

@pytest.mark.parametrize('control_class, executable, omnibox', [
    ('class Ui::InputField::Inner', 'telegram.exe', False),
    ('RichEditBox', 'searchhost.exe', False),
    ('TextBox', 'explorer.exe', False),
    ('OmniboxViewViews', 'chrome.exe', True),
])
def test_instant_uia_single_batch(reader, control_class, executable, omnibox):
    obj, element, send, ack = reader
    element.CurrentClassName = control_class
    element.CurrentControlType = 50004
    element.GetRuntimeId = lambda: (1, 2)
    send.side_effect = None
    options = {'omnibox_identity': (1, 2)} if omnibox else {}
    with patch('services.direct_conversion.window_executable', return_value=executable):
        outcome = try_direct_conversion('en', 'ru', 100, mode='instant', delay_ms=150, **options)
    assert outcome.status == 'input_verified'
    send.assert_called_once()
    assert len(send.call_args.args[0]) == 12
    obj.select_character.assert_not_called()
    obj.revalidate.assert_called_once()
    ack.assert_called_once()
    assert ack.call_args.args[-2:] == ('before привет after', 'before привет')


@pytest.mark.parametrize('mode', ['instant', 'animated'])
@pytest.mark.parametrize('source,target,text,expected', [
    ('en', 'ru', 'ghbdtn\n\nghbdtn', 'привет\n\nпривет'),
    ('ru', 'en', 'привет\n\nпривет', 'ghbdtn\n\nghbdtn'),
])
def test_telegram_multiline_preserves_line_breaks(reader, mode, source, target, text, expected):
    obj, element, send, ack = reader
    element.CurrentClassName = 'class Ui::InputField::Inner'
    element.CurrentControlType = 50004
    obj.read.return_value.text = text
    obj.document_text.return_value = 'before ' + text + ' after'
    with patch('services.direct_conversion.window_executable', return_value='telegram.exe'), \
         patch('services.direct_conversion.time.sleep') as delay:
        outcome = try_direct_conversion(source, target, 100, mode=mode, delay_ms=150)
    assert outcome.status == 'input_verified'
    assert obj.document_text.return_value == 'before ' + expected + ' after'
    assert send.call_count == ack.call_count == (2 if mode == 'instant' else 12)
    assert all(len(call.args[0]) == (12 if mode == 'instant' else 2) for call in send.call_args_list)
    assert all(event.ki.wScan not in (9, 10, 13) for call in send.call_args_list for event in call.args[0])
    assert delay.call_count == (0 if mode == 'instant' else 12)


def test_instant_uia_unverified_no_retry(reader):
    obj, element, send, ack = reader
    element.CurrentClassName = 'class Ui::InputField::Inner'
    element.CurrentControlType = 50004
    send.side_effect = None
    ack.side_effect = InputVerificationError('not acknowledged')
    with patch('services.direct_conversion.window_executable', return_value='telegram.exe'), \
         pytest.raises(InputVerificationError):
        try_direct_conversion('en', 'ru', 100, mode='instant')
    send.assert_called_once()


def test_instant_uia_unexposed_no_fallback(reader):
    obj, element, send, ack = reader
    element.CurrentClassName = 'native-edit-context'
    obj.read.side_effect = SelectionUnavailable()
    assert try_direct_conversion('en', 'ru', 100, mode='instant').status == 'direct_unavailable'
    send.assert_not_called()


def test_instant_native_mode_is_forwarded(reader):
    obj, element, send, _ = reader
    element.CurrentClassName = 'Edit'
    with patch('services.direct_conversion.NativeEdit') as native, \
         patch('services.direct_conversion.convert_native_edit', return_value=('input_verified', 'Verified.')) as run:
        assert try_direct_conversion('en', 'ru', 100, mode='instant').status == 'input_verified'
        run.assert_called_once_with(native.return_value, 'en', 'ru', 0, mode='instant')
    send.assert_not_called()


@pytest.mark.parametrize('source,target,text,expected', [
    ('en', 'ru', 'original text text', 'щкшпштфд еуче еуче'),
    ('ru', 'en', 'щкшпштфд еуче еуче', 'original text text'),
    ('en', 'ru', 'ghbdtn\n\nvbh', 'привет\n\nмир'),
])
@pytest.mark.parametrize('allow_fallback', [False, True])
@pytest.mark.parametrize('delay_ms', [0, 150])
def test_notepad_instant_uses_verified_zero_delay(reader, source, target, text, expected, allow_fallback, delay_ms):
    obj, element, send, ack = reader
    obj.read.return_value.text = text
    obj.document_text.return_value = 'before ' + text + ' after'
    with patch('services.conversion.perform_conversion') as clipboard, \
         patch('services.direct_conversion.time.sleep') as delay:
        result = convert_selection(source, target, conversion_mode='instant',
                                   animation_delay_ms=delay_ms,
                                   allow_clipboard_fallback=allow_fallback)
    assert result.status == ConversionStatus.INPUT_VERIFIED
    assert obj.document_text.return_value == 'before ' + expected + ' after'
    changed = sum(a != b for a, b in zip(text, expected))
    assert send.call_count == obj.select_character.call_count == ack.call_count == changed
    assert all(len(call.args[0]) == 2 for call in send.call_args_list)
    delay.assert_not_called()
    clipboard.assert_not_called()


def test_notepad_instant_failed_ack_never_retries(reader):
    obj, _, send, ack = reader
    ack.side_effect = InputVerificationError('not acknowledged')
    with patch('services.conversion.perform_conversion') as clipboard:
        result = convert_selection('en', 'ru', conversion_mode='instant',
                                   allow_clipboard_fallback=True)
    assert result.status == ConversionStatus.INPUT_FAILED
    assert obj.document_text.return_value == 'before пhbdtn after'
    send.assert_called_once()
    ack.assert_called_once()
    clipboard.assert_not_called()


def test_notepad_instant_unavailable_selection_never_falls_back(reader):
    obj, _, send, ack = reader
    obj.read.side_effect = SelectionUnavailable()
    with patch('services.conversion.perform_conversion') as clipboard:
        result = convert_selection('en', 'ru', conversion_mode='instant',
                                   allow_clipboard_fallback=True)
    assert result.status == ConversionStatus.DIRECT_UNAVAILABLE
    send.assert_not_called()
    clipboard.assert_not_called()


def test_telegram_multiline_span_preflight_failure_does_not_write(reader):
    obj, element, send, ack = reader
    element.CurrentClassName = 'class Ui::InputField::Inner'
    element.CurrentControlType = 50004
    obj.read.return_value.text = 'ghbdtn\n\nghbdtn'
    obj.document_text.return_value = 'before ghbdtn\n\nghbdtn after'
    first = SimpleNamespace(element=element, text='ghbdtn')
    obj.verified_span.side_effect = [first, UnsafeSelection('Bad span')]
    with patch('services.direct_conversion.window_executable', return_value='telegram.exe'), pytest.raises(UnsafeSelection):
        try_direct_conversion('en', 'ru', 100, mode='instant')
    send.assert_not_called()
    obj.select_character.assert_not_called()
    ack.assert_not_called()


def test_telegram_multiline_failed_ack_stops_without_retry(reader):
    obj, element, send, ack = reader
    element.CurrentClassName = 'class Ui::InputField::Inner'
    element.CurrentControlType = 50004
    obj.read.return_value.text = 'ghbdtn\n\nghbdtn'
    obj.document_text.return_value = 'before ghbdtn\n\nghbdtn after'
    ack.side_effect = InputVerificationError('not acknowledged')
    with patch('services.direct_conversion.window_executable', return_value='telegram.exe'), pytest.raises(InputVerificationError):
        try_direct_conversion('en', 'ru', 100, mode='instant')
    send.assert_called_once()
    assert obj.document_text.return_value == 'before привет\n\nghbdtn after'


def _notepad_native_fixture(reader, text, prefix='before ', suffix=' after'):
    from system.win32_edit import State, split_at, units
    from system.unicode_input import normalize_line_endings
    obj, _, _, _ = reader
    obj.read.return_value.text = text
    obj.document_context.return_value = (prefix, suffix)
    obj.document_text.return_value = normalize_line_endings(prefix + text + suffix)
    editor = Mock()
    current = State(prefix + text + suffix, units(prefix), units(prefix + text))
    editor.state.side_effect = lambda: current
    def select(start, end):
        nonlocal current
        current = State(current.text, start, end)
    def replace(value):
        nonlocal current
        left, _, right = split_at(current.text, current.start, current.end)
        caret = units(left + value)
        current = State(left + value + right, caret, caret)
        obj.document_text.return_value = normalize_line_endings(current.text)
        obj.caret_prefix.return_value = normalize_line_endings(left + value)
    editor.select.side_effect = select
    editor.replace.side_effect = replace
    return editor


@pytest.mark.parametrize('text,source,target,expected,writes', [
    ('original text text', 'en', 'ru', 'щкшпштфд еуче еуче', ['щкшпштфд еуче еуче']),
    ('щкшпштфд еуче еуче', 'ru', 'en', 'original text text', ['original text text']),
    ('ghbdtn\r\n\r\nvbh', 'en', 'ru', 'привет\n\nмир', ['привет', 'мир']),
    ('привет\n\nмир', 'ru', 'en', 'ghbdtn\n\nvbh', ['ghbdtn', 'vbh']),
])
def test_notepad_native_instant_replaces_verified_spans(reader, text, source, target, expected, writes):
    obj, _, send, ack = reader
    editor = _notepad_native_fixture(reader, text)
    with patch('services.direct_conversion.window_executable', return_value='notepad.exe'), \
         patch('services.direct_conversion.NativeNotepadEdit', return_value=editor), \
         patch('services.direct_conversion.time.sleep') as delay:
        outcome = try_direct_conversion(source, target, 100, mode='instant', delay_ms=150)
    assert outcome.status == 'input_verified'
    assert obj.document_text.return_value == 'before ' + expected + ' after'
    assert [call.args[0] for call in editor.replace.call_args_list] == writes
    assert ack.call_count == len(writes)
    send.assert_not_called()
    delay.assert_not_called()


def test_notepad_native_probe_mismatch_uses_existing_safe_path(reader):
    from system.win32_edit import State
    obj, _, send, _ = reader
    editor = _notepad_native_fixture(reader, 'ghbdtn')
    editor.state.side_effect = None
    editor.state.return_value = State('different ghbdtn after', 10, 16)
    with patch('services.direct_conversion.window_executable', return_value='notepad.exe'), \
         patch('services.direct_conversion.NativeNotepadEdit', return_value=editor):
        assert try_direct_conversion('en', 'ru', 100, mode='instant').status == 'input_verified'
    editor.replace.assert_not_called()
    editor.select.assert_not_called()
    assert send.call_count == 6
    assert obj.document_text.return_value == 'before привет after'


def test_notepad_native_failed_write_never_retries_or_uses_unicode(reader):
    from system.win32_edit import EditError
    _, _, send, ack = reader
    editor = _notepad_native_fixture(reader, 'ghbdtn')
    editor.replace.side_effect = EditError('timeout')
    with patch('services.direct_conversion.window_executable', return_value='notepad.exe'), \
         patch('services.direct_conversion.NativeNotepadEdit', return_value=editor), \
         pytest.raises(InputVerificationError):
        try_direct_conversion('en', 'ru', 100, mode='instant')
    editor.replace.assert_called_once()
    send.assert_not_called()
    ack.assert_not_called()


def test_notepad_native_animated_route_unchanged(reader):
    _, _, send, _ = reader
    with patch('services.direct_conversion.NativeNotepadEdit') as native:
        assert try_direct_conversion('en', 'ru', 100, mode='animated').status == 'input_verified'
    native.assert_not_called()
    assert send.call_count == 6


@pytest.mark.parametrize('mode', ['animated', 'instant'])
def test_discord_uses_new_route_not_generic_range_selection(reader, mode):
    obj, element, send, _ = reader
    element.CurrentClassName = 'markup_a editor_b slateTextArea_c'
    element.CurrentControlType = 50004
    with patch('services.direct_conversion.window_executable', return_value='discord.exe'), \
         patch('services.direct_conversion.convert_discord', return_value=('input_verified', 'Verified.')) as route:
        result = try_direct_conversion('en', 'ru', 100, mode=mode, delay_ms=50)
    assert result.status == 'input_verified'
    assert route.call_args.args[-3:-1] == (50, mode)
    obj.character_range.assert_not_called()
    obj.select_character.assert_not_called()
    send.assert_not_called()


@pytest.mark.parametrize('mode', ['animated', 'instant'])
def test_realbox_uses_verified_navigation(reader, mode):
    obj, element, send, _ = reader
    identity = (7, (1, 2), (3, 4))
    element.CurrentClassName = ''
    element.CurrentControlType = 50003
    with patch('services.direct_conversion.RealboxReader', return_value=obj), \
         patch('services.direct_conversion.focused_identity', return_value=identity), \
         patch('services.direct_conversion.window_executable', return_value='chrome.exe'), \
         patch('services.direct_conversion.foreground_snapshot', return_value=(100, 7, 9, ('activity', 1))), \
         patch('services.direct_conversion.convert_discord', return_value=('input_verified', 'Realbox verified')) as navigation:
        result = try_direct_conversion('en', 'ru', 100, realbox_identity=identity, mode=mode)
    assert result.status == 'input_verified'
    assert navigation.call_args.kwargs['label'] == 'Realbox'
    assert navigation.call_args.args[9] == mode
    send.assert_not_called()


def test_realbox_stale_identity_aborts_before_input(reader):
    _, element, send, _ = reader
    element.CurrentClassName = ''
    element.CurrentControlType = 50003
    with patch('services.direct_conversion.focused_identity', return_value=None), \
         patch('services.direct_conversion.window_executable', return_value='chrome.exe'), \
         patch('services.direct_conversion.foreground_snapshot', return_value=(100, 7, 9, ('activity', 1))):
        with pytest.raises(UnsafeSelection, match='Realbox identity changed'):
            try_direct_conversion('en', 'ru', 100, realbox_identity=(7, (1, 2), (3, 4)))
    send.assert_not_called()


def test_realbox_never_uses_clipboard_fallback():
    with patch('services.conversion.win32gui.GetForegroundWindow', return_value=100), \
         patch('services.conversion.try_direct_conversion', return_value=DirectOutcome('fallback', 'Unavailable')) as direct, \
         patch('services.conversion.perform_conversion') as clipboard:
        result = convert_selection('en', 'ru', direct_enabled=False, allow_clipboard_fallback=True,
                                   realbox_identity=(7, (1, 2), (3, 4)))
    assert result.status == ConversionStatus.DIRECT_UNAVAILABLE
    assert direct.call_args.kwargs['realbox_identity'] == (7, (1, 2), (3, 4))
    clipboard.assert_not_called()
