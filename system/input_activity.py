"""Track interrupting input, never key codes, text, coordinates or clipboard data.
Low-level callbacks only count events and forward them; they never block input.
"""
import ctypes
from ctypes import wintypes
from threading import Event, Thread
from contextlib import contextmanager
from system.unicode_input import OWN_INPUT_MARKER


class _KeyboardHookMetadata(ctypes.Structure):
    _fields_ = [("_vk", ctypes.c_uint32), ("_scan", ctypes.c_uint32),
                ("flags", ctypes.c_uint32), ("_time", ctypes.c_uint32),
                ("extra", ctypes.c_size_t)]

WM_MOUSEMOVE = 0x0200
WM_MOUSEWHEEL = 0x020A
WM_MOUSEHWHEEL = 0x020E
MOUSE_BUTTON_MESSAGES = frozenset((0x0201, 0x0202, 0x0203, 0x0204, 0x0205, 0x0206,
                                  0x0207, 0x0208, 0x0209, 0x020B, 0x020C, 0x020D))
KEY_MESSAGES = frozenset((0x0100, 0x0101, 0x0104, 0x0105))


def interrupts(kind, message):
    if kind == 'keyboard':
        return message in KEY_MESSAGES
    if kind == 'mouse':
        return message in MOUSE_BUTTON_MESSAGES
    return True


class InputActivity:
    def __init__(self):
        self.epoch = 0
        self.ready = Event()
        self.stop = Event()
        self.running = False
        self.thread = None
        self.thread_id = None
        self.user = None

    def observe(self, kind, message, *, flags=0, extra_info=0):
        # Called only by the hook thread. Python integer assignments are atomic
        # in the supported regular CPython build; no per-event data is stored.
        if kind == "keyboard" and flags & 0x10 and extra_info == OWN_INPUT_MARKER:
            return  # Only our explicitly tagged synthetic input.
        if interrupts(kind, message):
            self.epoch += 1

    def token(self):
        if not self.running or not self.thread or not self.thread.is_alive():
            return None
        return self.epoch

    def start(self):
        self.thread = Thread(target=self._run, name='keyswitcher-input-activity', daemon=True)
        self.thread.start()
        self.ready.wait(3.0)
        return self

    def close(self):
        self.stop.set()
        if self.user is not None and self.thread_id is not None:
            self.user.PostThreadMessageW(self.thread_id, 0x0012, 0, 0)  # WM_QUIT
        if self.thread is not None:
            self.thread.join(timeout=3.0)
        self.running = False

    def _run(self):
        hooks = []
        try:
            user = ctypes.WinDLL('user32', use_last_error=True)
            kernel = ctypes.WinDLL('kernel32', use_last_error=True)
            result_type = ctypes.c_ssize_t  # LRESULT, pointer-sized on Windows
            callback_type = ctypes.WINFUNCTYPE(result_type, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)
            user.SetWindowsHookExW.argtypes = (ctypes.c_int, callback_type, wintypes.HINSTANCE, wintypes.DWORD)
            user.SetWindowsHookExW.restype = wintypes.HANDLE
            user.CallNextHookEx.argtypes = (wintypes.HANDLE, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)
            user.CallNextHookEx.restype = result_type
            user.UnhookWindowsHookEx.argtypes = (wintypes.HANDLE,)
            user.UnhookWindowsHookEx.restype = wintypes.BOOL
            user.PeekMessageW.argtypes = (ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT, wintypes.UINT)
            user.PeekMessageW.restype = wintypes.BOOL
            user.GetMessageW.argtypes = (ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT)
            user.GetMessageW.restype = ctypes.c_int
            user.PostThreadMessageW.argtypes = (wintypes.DWORD, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
            user.PostThreadMessageW.restype = wintypes.BOOL
            kernel.GetCurrentThreadId.argtypes = ()
            kernel.GetCurrentThreadId.restype = wintypes.DWORD
            kernel.GetModuleHandleW.argtypes = (wintypes.LPCWSTR,)
            kernel.GetModuleHandleW.restype = wintypes.HMODULE
            message = wintypes.MSG()
            user.PeekMessageW(ctypes.byref(message), None, 0, 0, 0)  # Create thread queue.
            self.thread_id = kernel.GetCurrentThreadId()
            self.user = user
            module = kernel.GetModuleHandleW(None)
            if not module:
                return

            def callback(kind):
                @callback_type
                def handle(code, wparam, lparam):
                    # Read only injection flags and the marker, never key codes or positions.
                    if code == 0:
                        if kind == 'keyboard' and lparam:
                            metadata = ctypes.cast(lparam, ctypes.POINTER(_KeyboardHookMetadata)).contents
                            self.observe(kind, int(wparam), flags=metadata.flags, extra_info=metadata.extra)
                        else:
                            self.observe(kind, int(wparam))
                    return user.CallNextHookEx(None, code, wparam, lparam)
                return handle

            # Retain callback objects until the hooks are removed.
            callbacks = (callback('keyboard'), callback('mouse'))
            for hook_type, proc in zip((13, 14), callbacks):  # WH_KEYBOARD_LL, WH_MOUSE_LL
                hook = user.SetWindowsHookExW(hook_type, proc, module, 0)
                if not hook:
                    return
                hooks.append(hook)
            if self.stop.is_set():
                return
            self.running = True
            self.ready.set()
            while not self.stop.is_set():
                if user.GetMessageW(ctypes.byref(message), None, 0, 0) <= 0:
                    break
        except Exception:
            # Unavailable monitor: callers retain the conservative timestamp guard.
            pass
        finally:
            self.running = False
            for hook in hooks:
                user.UnhookWindowsHookEx(hook)
            self.ready.set()


_active = None


@contextmanager
def activity_session():
    global _active
    monitor = InputActivity().start()
    _active = monitor
    try:
        yield monitor
    finally:
        monitor.close()
        _active = None


def activity_token(last_input_time):
    """Different modes never compare equal: a failed monitor cancels active routes."""
    token = _active.token() if _active is not None else None
    if token is None:
        return ('timestamp', last_input_time)
    return ('activity', token)
