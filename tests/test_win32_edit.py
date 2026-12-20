from unittest.mock import Mock
import pytest
from system.win32_edit import State, EditError, split_at, units, convert_native_edit


class FakeEdit:
    def __init__(self, text, start=0, end=None):
        self.current = State(text, start, units(text) if end is None else end)
        self.writes = []

    def state(self):
        return self.current

    def select(self, start, end):
        self.current = State(self.current.text, start, end)

    def replace(self, text):
        before, _, after = split_at(self.current.text, self.current.start, self.current.end)
        self.writes.append(text)
        caret = units(before + text)
        self.current = State(before + text + after, caret, caret)


@pytest.mark.parametrize('original,source,target,expected', [
    ('ghbdtn', 'en', 'ru', 'привет'),
    ('привет', 'ru', 'en', 'ghbdtn'),
    ('Yjdfz gfgrf', 'en', 'ru', 'Новая папка'),
    ('ghbdtn vbh', 'en', 'ru', 'привет мир'),
])
def test_conversion(original, source, target, expected):
    editor = FakeEdit(original)
    assert convert_native_edit(editor, source, target, 0)[0] == 'input_verified'
    assert editor.current.text == expected


def test_partial_selection_preserves_surrounding_text_and_astral_characters():
    editor = FakeEdit('😀 ghbdtn / 😀', 3, 9)
    assert convert_native_edit(editor, 'en', 'ru', 0)[0] == 'input_verified'
    assert editor.current.text == '😀 привет / 😀'
    assert editor.current.start == editor.current.end == 9


def test_invalid_surrogate_boundary():
    editor = FakeEdit('😀ghbdtn', 1, 8)
    assert convert_native_edit(editor, 'en', 'ru', 0)[0] == 'unsafe_selection'
    assert not editor.writes


@pytest.mark.parametrize('text,start,end,status', [
    ('123', 0, 3, 'unchanged_text'), ('ghbdtn', 2, 2, 'no_text'),
    ('g'*257, 0, 257, 'unsafe_selection'),
])
def test_no_write(text, start, end, status):
    editor = FakeEdit(text, start, end)
    assert convert_native_edit(editor, 'en', 'ru', 0)[0] == status
    assert not editor.writes


def test_animation_only_for_changed_characters():
    editor = FakeEdit('g h')
    sleep = Mock()
    assert convert_native_edit(editor, 'en', 'ru', 100, sleep=sleep)[0] == 'input_verified'
    assert [c.args for c in sleep.call_args_list] == [(0.1,), (0.1,)]


def test_changed_selection_during_animation_stops_before_writing():
    editor = FakeEdit('ghbdtn')
    def changed(_):
        editor.select(2, 3)
    assert convert_native_edit(editor, 'en', 'ru', 50, sleep=changed)[0] == 'unsafe_selection'
    assert not editor.writes


def test_timeout_never_retries():
    editor = FakeEdit('ghbdtn')
    editor.replace = Mock(side_effect=EditError('timeout'))
    assert convert_native_edit(editor, 'en', 'ru', 0)[0] == 'input_failed'
    editor.replace.assert_called_once()


def test_unacknowledged_write_stops():
    editor = FakeEdit('ghbdtn')
    editor.replace = Mock()
    assert convert_native_edit(editor, 'en', 'ru', 0)[0] == 'input_failed'
    editor.replace.assert_called_once()


def test_interruption_after_first_character():
    editor = FakeEdit('ghbdtn')
    original = editor.replace
    def replace(text):
        original(text)
        editor.state = Mock(side_effect=EditError('focus changed'))
    editor.replace = replace
    assert convert_native_edit(editor, 'en', 'ru', 0)[0] == 'input_failed'
    assert editor.writes == ['п']


@pytest.fixture
def native_api(monkeypatch):
    import ctypes as C
    from ctypes import wintypes as W
    from types import SimpleNamespace
    import system.win32_edit as m
    user = Mock()
    user.GetClassNameW.side_effect = lambda hwnd, buf, size: (setattr(buf, 'value', 'Edit') or 4)
    user.GetWindowLongW.return_value = 0x40000000
    user.IsWindowUnicode.return_value = True
    user.IsWindowEnabled.return_value = True
    user.IsWindowVisible.return_value = True
    user.IsChild.return_value = True
    def process(hwnd, pointer):
        C.cast(pointer, C.POINTER(W.DWORD))[0] = 22
        return 1
    user.GetWindowThreadProcessId.side_effect = process
    def message(hwnd, msg, wparam, lparam, flags, timeout, result):
        C.cast(result, C.POINTER(C.c_size_t))[0] = 0
        return 1
    user.SendMessageTimeoutW.side_effect = message
    monkeypatch.setattr(m.C, 'WinDLL', lambda *args, **kwargs: user, raising=False)
    snapshot = Mock(return_value=(100, 22, 101, ('activity', 0)))
    monkeypatch.setattr(m, 'foreground_snapshot', snapshot)
    focus = SimpleNamespace(CurrentNativeWindowHandle=101, CurrentProcessId=22, CurrentControlType=50004)
    return m, user, snapshot, focus


@pytest.mark.parametrize('style', [0, 0x40000020, 0x40000800, 0x40002000])
def test_ineligible_styles_rejected_before_text_read(native_api, style):
    m, user, _, focus = native_api
    user.GetWindowLongW.return_value = style
    with pytest.raises(EditError):
        m.NativeEdit(100, focus, Mock())
    user.SendMessageTimeoutW.assert_not_called()


def test_native_input_epoch_change_rejected(native_api):
    m, user, snapshot, focus = native_api
    native = m.NativeEdit(100, focus, Mock())
    user.SendMessageTimeoutW.reset_mock()
    snapshot.return_value = (100, 22, 101, ('activity', 1))
    with pytest.raises(EditError):
        native.replace('п')
    user.SendMessageTimeoutW.assert_not_called()


def test_native_message_failure_is_not_retried(native_api):
    m, user, _, focus = native_api
    native = m.NativeEdit(100, focus, Mock())
    user.SendMessageTimeoutW.reset_mock()
    user.SendMessageTimeoutW.side_effect = None
    user.SendMessageTimeoutW.return_value = 0
    with pytest.raises(EditError):
        native._message(0x00C2, 1, 0)
    user.SendMessageTimeoutW.assert_called_once()


@pytest.mark.parametrize('snapshot_value,hwnd,reason', [
    (None, 101, 'foreground-snapshot-unavailable'),
    ((100, 22, 101, 0), 0, 'uia-native-hwnd-missing'),
    ((999, 22, 101, 0), 101, 'foreground-window-mismatch'),
    ((100, 99, 101, 0), 101, 'foreground-pid-mismatch'),
    ((100, 22, 102, 0), 101, 'keyboard-hwnd-mismatch'),
])
def test_eligibility_identity_diagnostics(native_api, snapshot_value, hwnd, reason):
    m, user, snapshot, focus = native_api
    snapshot.return_value = snapshot_value
    focus.CurrentNativeWindowHandle = hwnd
    with pytest.raises(m.EditEligibilityError) as error:
        m.NativeEdit(100, focus, Mock())
    assert error.value.reason == reason
    user.SendMessageTimeoutW.assert_not_called()


@pytest.mark.parametrize('style,reason', [
    (0x40000008, 'style-uppercase'),
    (0x40000010, 'style-lowercase'), (0x40000020, 'style-password'),
    (0x40000800, 'style-readonly'), (0x40002000, 'style-number'),
])
def test_eligibility_style_diagnostics(native_api, style, reason):
    m, user, _, focus = native_api
    user.GetWindowLongW.return_value = style
    with pytest.raises(m.EditEligibilityError) as error:
        m.NativeEdit(100, focus, Mock())
    assert error.value.reason == reason
    user.SendMessageTimeoutW.assert_not_called()


def test_eligibility_password_message_failure(native_api):
    m, user, _, focus = native_api
    user.SendMessageTimeoutW.side_effect = None
    user.SendMessageTimeoutW.return_value = 0
    with pytest.raises(m.EditEligibilityError) as error:
        m.NativeEdit(100, focus, Mock())
    assert error.value.reason == 'password-check-message-failed'
    user.SendMessageTimeoutW.assert_called_once()


def test_eligibility_uia_guard_failure_has_fixed_reason(native_api):
    m, user, _, focus = native_api
    with pytest.raises(m.EditEligibilityError) as error:
        m.NativeEdit(100, focus, Mock(side_effect=RuntimeError('sensitive fixture')))
    assert error.value.reason == 'uia-focus-guard-failed'
    assert 'sensitive fixture' not in str(error.value)
    user.SendMessageTimeoutW.assert_not_called()


@pytest.mark.parametrize('text', ['ghbdtn', 'ghbdtn\r\nvbh', 'ghbdtn\nvbh', 'ghbdtn\rvbh', 'ghbdtn\tvbh'])
def test_multiline_style_requires_single_line_content(native_api, text):
    import ctypes as C
    m, user, _, focus = native_api
    user.GetWindowLongW.return_value = 0x40000004
    def message(hwnd, msg, wparam, lparam, flags, timeout, result):
        value = 0
        if msg == 0x00B0:
            value = len(text) << 16
        elif msg == 0x000E:
            value = len(text)
        elif msg == 0x000D:
            C.memmove(lparam, C.create_unicode_buffer(text), (len(text) + 1) * C.sizeof(C.c_wchar))
            value = len(text)
        C.cast(result, C.POINTER(C.c_size_t))[0] = value
        return 1
    user.SendMessageTimeoutW.side_effect = message
    native = m.NativeEdit(100, focus, Mock())
    if any(c in text for c in '\r\n\t'):
        assert convert_native_edit(native, 'en', 'ru', 0)[0] == 'unsafe_selection'
        assert not any(c.args[1] in (0x00B1, 0x00C2) for c in user.SendMessageTimeoutW.call_args_list)
    else:
        assert native.state() == State(text, 0, len(text))


@pytest.mark.parametrize('bit', [0x0008, 0x0010, 0x0020, 0x0800, 0x2000])
def test_multiline_style_does_not_override_protection(native_api, bit):
    m, user, _, focus = native_api
    user.GetWindowLongW.return_value = 0x40000004 | bit
    with pytest.raises(EditError):
        m.NativeEdit(100, focus, Mock())
    user.SendMessageTimeoutW.assert_not_called()

def test_instant_edit_is_one_operation_and_preserves_surrounding_text():
    editor = FakeEdit('😀 ghbdtn / 😀', 3, 9)
    assert convert_native_edit(editor, 'en', 'ru', 150, mode='instant', sleep=Mock(side_effect=AssertionError))[0] == 'input_verified'
    assert editor.writes == ['привет']
    assert editor.current == State('😀 привет / 😀', 9, 9)


def test_instant_timeout_never_retries():
    editor = FakeEdit('ghbdtn')
    editor.replace = Mock(side_effect=EditError('timeout'))
    assert convert_native_edit(editor, 'en', 'ru', 0, mode='instant')[0] == 'input_failed'
    editor.replace.assert_called_once_with('привет')


def test_instant_selection_change_never_writes():
    editor = FakeEdit('ghbdtn')
    editor.state = Mock(side_effect=[State('ghbdtn', 0, 6), State('ghbdtn', 1, 6)])
    assert convert_native_edit(editor, 'en', 'ru', 0, mode='instant')[0] == 'unsafe_selection'
    assert not editor.writes


@pytest.mark.parametrize('mode,allowed', [(1, True), (5, True), (2, False), (3, False), (0, False)])
def test_notepad_native_plain_mode_is_required(native_api, mode, allowed):
    import ctypes as C
    m, user, _, focus = native_api
    user.GetClassNameW.side_effect = lambda hwnd, buf, size: (setattr(buf, 'value', 'RichEditD2DPT') or 13)
    def message(hwnd, msg, wparam, lparam, flags, timeout, result):
        C.cast(result, C.POINTER(C.c_size_t))[0] = mode if msg == 0x045A else 0
        return 1
    user.SendMessageTimeoutW.side_effect = message
    if allowed:
        m.NativeNotepadEdit(100, focus, Mock())
    else:
        with pytest.raises(m.EditEligibilityError) as error:
            m.NativeNotepadEdit(100, focus, Mock())
        assert error.value.reason == 'notepad-plain-text-mode-unverified'
    assert all(call.args[1] in (0x00D2, 0x045A) for call in user.SendMessageTimeoutW.call_args_list)


def test_notepad_query_cannot_send_cross_process_pointer(native_api):
    m, user, _, focus = native_api
    native = m.NativeEdit(100, focus, Mock())
    user.SendMessageTimeoutW.reset_mock()
    with pytest.raises(EditError):
        native._message(0x045A, 0, 123)
    user.SendMessageTimeoutW.assert_not_called()
