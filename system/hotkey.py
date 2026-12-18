# Provides direct access to native Windows API functions.
import ctypes
from ctypes import wintypes

import win32con
import win32api


user32 = ctypes.WinDLL("user32", use_last_error=True)


# Windows API function signatures.
user32.RegisterHotKey.argtypes = (
    wintypes.HWND,
    ctypes.c_int,
    wintypes.UINT,
    wintypes.UINT,
)
user32.RegisterHotKey.restype = wintypes.BOOL

user32.UnregisterHotKey.argtypes = (
    wintypes.HWND,
    ctypes.c_int,
)
user32.UnregisterHotKey.restype = wintypes.BOOL

user32.GetMessageW.argtypes = (
    ctypes.POINTER(wintypes.MSG),
    wintypes.HWND,
    wintypes.UINT,
    wintypes.UINT,
)
user32.GetMessageW.restype = wintypes.BOOL


# Prevents repeated hotkey events while holding a key.
MOD_NOREPEAT = 0x4000
MAX_HOTKEY_AGE_MS = 350

def fresh_hotkey(message_time, tick):
    """GetTickCount/MSG.time are 32-bit millisecond counters; handle wraparound."""
    return ((int(tick) - int(message_time)) & 0xFFFFFFFF) <= MAX_HOTKEY_AGE_MS


# Maps configuration modifiers to Windows modifier flags.
MODIFIER_CODES = {
    "ctrl": win32con.MOD_CONTROL,
    "shift": win32con.MOD_SHIFT,
    "alt": win32con.MOD_ALT,
    "win": win32con.MOD_WIN,
}


# Maps configuration modifiers to virtual-key codes.
MODIFIER_KEYS = {
    "ctrl": (win32con.VK_CONTROL,),
    "shift": (win32con.VK_SHIFT,),
    "alt": (win32con.VK_MENU,),
    "win": (win32con.VK_LWIN, win32con.VK_RWIN),
}


def register_hotkey(
    hotkey_id: int,
    modifiers: int,
    key: int
) -> None:
    success = user32.RegisterHotKey(
        None,
        hotkey_id,
        modifiers | MOD_NOREPEAT,
        key
    )

    if not success:
        error_code = ctypes.get_last_error()

        raise RuntimeError(
            f"Failed to register hotkey {hotkey_id}: "
            f"{ctypes.WinError(error_code)}"
        )


def unregister_hotkey(hotkey_id: int) -> None:
    if not user32.UnregisterHotKey(None, hotkey_id):
        raise ctypes.WinError(ctypes.get_last_error())


def wait_for_hotkey() -> int | None:
    message = wintypes.MSG()

    while True:
        result = user32.GetMessageW(
            ctypes.byref(message),
            None,
            0,
            0
        )

        if result == -1:
            raise ctypes.WinError(ctypes.get_last_error())

        if result == 0:
            return None

        if message.message == win32con.WM_HOTKEY and fresh_hotkey(message.time, win32api.GetTickCount()):
            return int(message.wParam)


def parse_modifiers(modifiers: list[str]) -> int:
    result = 0

    for modifier in modifiers:
        result |= MODIFIER_CODES[modifier]

    return result


def parse_key(key: str) -> int:
    return int(key, 0)

# Nonblocking retrieval for a managed engine process.
user32.PeekMessageW.argtypes = (
    ctypes.POINTER(wintypes.MSG), wintypes.HWND,
    wintypes.UINT, wintypes.UINT, wintypes.UINT,
)
user32.PeekMessageW.restype = wintypes.BOOL


def poll_hotkey():
    message = wintypes.MSG()
    while user32.PeekMessageW(ctypes.byref(message), None,
                              win32con.WM_HOTKEY, win32con.WM_HOTKEY, 1):
        if fresh_hotkey(message.time, win32api.GetTickCount()):
            return int(message.wParam)
    return None


def discard_pending_hotkeys(exit_id=3):
    """Do not replay conversion chords accumulated during a blocking direct edit."""
    message = wintypes.MSG()
    exiting = False
    while user32.PeekMessageW(ctypes.byref(message), None,
                              win32con.WM_HOTKEY, win32con.WM_HOTKEY, 1):
        exiting |= int(message.wParam) == exit_id
    return exiting
