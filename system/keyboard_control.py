import win32api
import win32con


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