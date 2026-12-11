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
