import ctypes
import pytest
from system.unicode_input import INPUT, build_unicode_inputs


def test_input_size():
    assert ctypes.sizeof(INPUT) == (40 if ctypes.sizeof(ctypes.c_void_p) == 8 else 28)

@pytest.mark.parametrize('text,units', [('A', [65]), ('я', [1103]), ('😊', [0xD83D, 0xDE0A])])
def test_unicode_events(text, units):
    events = build_unicode_inputs(text)
    assert len(events) == 2 * len(units)
    for i, unit in enumerate(units):
        down, up = events[2*i:2*i+2]
        assert down.type == up.type == 1
        assert down.ki.wVk == up.ki.wVk == 0
        assert down.ki.wScan == up.ki.wScan == unit
        assert down.ki.dwFlags == 4
        assert up.ki.dwFlags == 6

@pytest.mark.parametrize('text', ['', '\n', '\t', '\x00', '\ud800', 'a'*4097])
def test_reject_unsafe_text(text):
    with pytest.raises(ValueError):
        build_unicode_inputs(text)


def test_normalize_line_endings_preserves_blank_lines_and_emoji():
    from system.unicode_input import normalize_line_endings
    assert normalize_line_endings('A\r\n\r\n😊\rB') == 'A\n\n😊\nB'


@pytest.mark.parametrize('key', [0x43, 0x56])
def test_key_chord_event_order(key):
    from system.unicode_input import build_key_chord_inputs
    events = build_key_chord_inputs(0x11, key)
    assert [(e.ki.wVk, e.ki.dwFlags) for e in events] == [(0x11, 0), (key, 0), (key, 2), (0x11, 2)]


def test_key_chord_submits_all_events_in_one_call(monkeypatch):
    from unittest.mock import Mock
    from system.unicode_input import send_key_chord
    api = Mock()
    api.GetAsyncKeyState.return_value = 0
    api.SendInput.return_value = 4
    monkeypatch.setattr(ctypes, 'WinDLL', Mock(return_value=api), raising=False)
    assert send_key_chord(0x11, 0x43) == 4
    api.SendInput.assert_called_once()
    assert api.SendInput.call_args.args[0] == 4


def test_key_chord_does_not_send_with_key_already_pressed(monkeypatch):
    from unittest.mock import Mock
    from system.unicode_input import send_key_chord, UnicodeInputError
    api = Mock()
    api.GetAsyncKeyState.side_effect = lambda key: 0x8000 if key == 0x43 else 0
    monkeypatch.setattr(ctypes, 'WinDLL', Mock(return_value=api), raising=False)
    with pytest.raises(UnicodeInputError):
        send_key_chord(0x11, 0x43)
    api.SendInput.assert_not_called()


def test_partial_key_chord_only_releases_keys(monkeypatch):
    from unittest.mock import Mock
    from system.unicode_input import send_key_chord, UnicodeInputError
    api = Mock()
    api.GetAsyncKeyState.return_value = 0
    api.SendInput.side_effect = [2, 2]
    monkeypatch.setattr(ctypes, 'WinDLL', Mock(return_value=api), raising=False)
    with pytest.raises(UnicodeInputError):
        send_key_chord(0x11, 0x43)
    assert api.SendInput.call_count == 2
    releases = api.SendInput.call_args.args[1]
    assert [(e.ki.wVk, e.ki.dwFlags) for e in releases] == [(0x43, 2), (0x11, 2)]


def test_navigation_events_use_only_shift_and_extended_arrows():
    from system.unicode_input import build_navigation_inputs, OWN_INPUT_MARKER
    events = build_navigation_inputs(0x27, 2, extend=True)
    assert [(e.ki.wVk, e.ki.dwFlags) for e in events] == [(16,0),(39,1),(39,3),(39,1),(39,3),(16,2)]
    assert all(e.ki.dwExtraInfo == OWN_INPUT_MARKER for e in events)


@pytest.mark.parametrize('key,count', [(13,1),(9,1),(39,0),(39,257)])
def test_navigation_rejects_non_arrow_and_unbounded_events(key,count):
    from system.unicode_input import build_navigation_inputs
    with pytest.raises(ValueError):
        build_navigation_inputs(key,count)
