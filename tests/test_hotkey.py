from unittest.mock import patch

import pytest
import win32con

from system.hotkey import (
    MOD_NOREPEAT,
    parse_modifiers,
    parse_key,
    register_hotkey,
    unregister_hotkey,
)


@pytest.mark.parametrize(
    "modifiers, expected",
    [
        (["ctrl"], win32con.MOD_CONTROL),
        (["shift"], win32con.MOD_SHIFT),
        (["alt"], win32con.MOD_ALT),
        (["win"], win32con.MOD_WIN),
        (["ctrl", "shift"], 6),
        (["ctrl", "alt"], 3),
        (["shift", "ctrl"], 6),
        ([], 0),
    ]
)
def test_parse_modifiers(modifiers, expected):
    assert parse_modifiers(modifiers) == expected


def test_unknown_modifier():
    with pytest.raises(KeyError):
        parse_modifiers(["unknown"])


@pytest.mark.parametrize(
    "key, expected",
    [
        ("0xE2", 226),
        ("0xDC", 220),
        ("0x7A", 122),
        ("0x78", 120),
        ("226", 226),
    ]
)
def test_parse_key(key, expected):
    assert parse_key(key) == expected


def test_invalid_key():
    with pytest.raises(ValueError):
        parse_key("invalid")


def test_register_hotkey():
    with patch(
        "system.hotkey.user32.RegisterHotKey",
        return_value=True
    ) as register:

        register_hotkey(
            1,
            win32con.MOD_CONTROL,
            0xE2
        )

        register.assert_called_once_with(
            None,
            1,
            win32con.MOD_CONTROL | MOD_NOREPEAT,
            0xE2
        )


def test_register_hotkey_failure():
    with (
        patch(
            "system.hotkey.user32.RegisterHotKey",
            return_value=False
        ),
        patch(
            "system.hotkey.ctypes.get_last_error",
            return_value=1409
        ),
    ):
        with pytest.raises(RuntimeError):
            register_hotkey(1, 6, 0xE2)


def test_unregister_hotkey():
    with patch(
        "system.hotkey.user32.UnregisterHotKey",
        return_value=True
    ) as unregister:

        unregister_hotkey(1)

        unregister.assert_called_once_with(
            None,
            1
        )


def test_unregister_hotkey_failure():
    with (
        patch(
            "system.hotkey.user32.UnregisterHotKey",
            return_value=False
        ),
        patch(
            "system.hotkey.ctypes.get_last_error",
            return_value=1419
        ),
    ):
        with pytest.raises(OSError):
            unregister_hotkey(1)

def test_hotkey_age_and_wraparound():
    from system.hotkey import fresh_hotkey
    assert fresh_hotkey(100, 450)
    assert not fresh_hotkey(100, 451)
    assert fresh_hotkey(0xFFFFFFFE, 1)
    assert not fresh_hotkey(1000, 900)
