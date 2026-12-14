import win32api
import win32con
import time

from system.unicode_input import send_key_chord


def press_hotkey(*keys: int) -> None:
    send_key_chord(*keys)


def copy_selection() -> None:
    press_hotkey(win32con.VK_CONTROL, ord("C"))


def paste_selection() -> None:
    press_hotkey(win32con.VK_CONTROL, ord("V"))


def is_key_pressed(key: int) -> bool:
    return bool(
        win32api.GetAsyncKeyState(key) & 0x8000
    )


def wait_for_keys_release(
    *keys: int,
    timeout: float = 2.0,
    poll_interval: float = 0.02
) -> bool:
    deadline = time.monotonic() + timeout

    while time.monotonic() < deadline:
        if not any(is_key_pressed(key) for key in keys):
            return True

        time.sleep(poll_interval)

    return False