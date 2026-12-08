import win32api
import win32con
import time


def press_hotkey(*keys: int) -> None:
    pressed_keys = []

    try:
        for key in keys:
            win32api.keybd_event(key, 0, 0, 0)
            pressed_keys.append(key)

    finally:
        for key in reversed(pressed_keys):
            win32api.keybd_event(
                key,
                0,
                win32con.KEYEVENTF_KEYUP,
                0
            )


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