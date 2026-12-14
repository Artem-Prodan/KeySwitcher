import pytest
from system.hotkey_capture import capture_combination


@pytest.mark.parametrize("key,pressed,expected", [
    (0xE2, {0x11, 0x10}, (["ctrl", "shift"], "0xE2")),
    (0xDC, {0xA3, 0xA5}, (["ctrl", "alt"], "0xDC")),
    (0x78, {0xA2, 0xA0}, (["ctrl", "shift"], "0x78")),
    (0x41, {0x5B}, (["win"], "0x41")),
    (0x41, {0x11, 0xA2}, (["ctrl"], "0x41")),
    (0x11, {0x11}, None),
    (0x41, set(), None),
    (0, {0x11}, None),
    (255, {0x11}, None),
])
def test_capture_combination(key, pressed, expected):
    assert capture_combination(key, pressed.__contains__) == expected
