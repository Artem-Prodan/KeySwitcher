"""Conservative Windows foreground identification for adapter routing.
Do not read document text, titles or clipboard data. The Realbox probe checks only a fixed new-tab document identity.
"""
import ctypes
from ctypes import wintypes
from pathlib import PureWindowsPath
from contextlib import contextmanager
from functools import lru_cache
from threading import local
from system.input_activity import activity_token

VSCODE = frozenset(('code.exe', 'code - insiders.exe'))
CHROMIUM = frozenset(('chrome.exe', 'msedge.exe', 'brave.exe', 'opera.exe', 'vivaldi.exe',
                      'chromium.exe', 'ccleanerbrowser.exe', 'avastbrowser.exe', 'avgbrowser.exe'))


def family_for_executable(executable):
    name = PureWindowsPath(executable).name.casefold()
    if name in VSCODE:
        return 'vscode'
    if name in CHROMIUM:
        return 'chromium'
    return None


@lru_cache(maxsize=1)
def _apis():
    user = ctypes.WinDLL('user32', use_last_error=True)
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    user.GetForegroundWindow.argtypes = ()
    user.GetForegroundWindow.restype = wintypes.HWND
    user.GetWindowThreadProcessId.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.DWORD))
    user.GetWindowThreadProcessId.restype = wintypes.DWORD
    kernel.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.QueryFullProcessImageNameW.argtypes = (wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD))
    kernel.QueryFullProcessImageNameW.restype = wintypes.BOOL
    kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
    kernel.CloseHandle.restype = wintypes.BOOL
    user.GetLastInputInfo.argtypes = (ctypes.POINTER(_LastInput),)
    user.GetLastInputInfo.restype = wintypes.BOOL
    user.GetAsyncKeyState.argtypes = (ctypes.c_int,)
    user.GetAsyncKeyState.restype = ctypes.c_short
    user.GetGUIThreadInfo.argtypes = (wintypes.DWORD, ctypes.POINTER(_GUIThreadInfo))
    user.GetGUIThreadInfo.restype = wintypes.BOOL
    return user, kernel


def window_executable(hwnd):
    """Return the executable basename only; raise on uncertainty."""
    user, kernel = _apis()
    pid = wintypes.DWORD()
    if not user.GetWindowThreadProcessId(hwnd, ctypes.byref(pid)) or not pid.value:
        raise OSError('Foreground process unavailable.')
    process = kernel.OpenProcess(0x1000, False, pid.value)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not process:
        raise OSError('Foreground process unavailable.')
    try:
        buffer = ctypes.create_unicode_buffer(32768)
        size = wintypes.DWORD(len(buffer))
        if not kernel.QueryFullProcessImageNameW(process, 0, buffer, ctypes.byref(size)):
            raise OSError('Foreground executable unavailable.')
        return PureWindowsPath(buffer.value).name.casefold()
    finally:
        kernel.CloseHandle(process)


def window_family(hwnd):
    """Return a recognized family, None for other executables; raise on uncertainty."""
    return family_for_executable(window_executable(hwnd))

class _LastInput(ctypes.Structure):
    _fields_ = [('cbSize', wintypes.UINT), ('dwTime', wintypes.DWORD)]


class _GUIThreadInfo(ctypes.Structure):
    _fields_ = [('cbSize', wintypes.DWORD), ('flags', wintypes.DWORD),
                ('hwndActive', wintypes.HWND), ('hwndFocus', wintypes.HWND),
                ('hwndCapture', wintypes.HWND), ('hwndMenuOwner', wintypes.HWND),
                ('hwndMoveSize', wintypes.HWND), ('hwndCaret', wintypes.HWND),
                ('rcCaret', wintypes.RECT)]


def foreground_snapshot():
    """Exact foreground window, keyboard-focus HWND, PID and interrupting-input token."""
    user, _ = _apis()
    hwnd = user.GetForegroundWindow()
    pid = wintypes.DWORD()
    thread = user.GetWindowThreadProcessId(hwnd, ctypes.byref(pid)) if hwnd else 0
    gui = _GUIThreadInfo(); gui.cbSize = ctypes.sizeof(gui)
    last = _LastInput(); last.cbSize = ctypes.sizeof(last)
    if (not thread or not user.GetGUIThreadInfo(thread, ctypes.byref(gui)) or not gui.hwndFocus
            or gui.flags & 0x1E
            or any(user.GetAsyncKeyState(button) & 0x8000 for button in (1, 2, 4, 5, 6))
            or not user.GetLastInputInfo(ctypes.byref(last))
            or user.GetForegroundWindow() != hwnd):
        return None
    return (hwnd, pid.value, gui.hwndFocus, activity_token(last.dwTime))


# Cache an automation client per thread, never share COM interface objects across threads.
_focus_state = local()


@contextmanager
def focus_session(mta=False):
    _focus_state.reader = None
    _focus_state.com = None
    _focus_state.mta = mta
    try:
        yield
    finally:
        _focus_state.reader = None
        com = _focus_state.com
        _focus_state.com = None
        if com is not None:
            com.CoUninitialize()


def worker_focus_session():
    return focus_session(mta=True)


def _reader():
    if _focus_state.reader is None:
        import comtypes
        from system.ui_automation import SelectionReader
        if _focus_state.com is None:
            comtypes.CoInitializeEx(0 if _focus_state.mta else 2)
            _focus_state.com = comtypes
        _focus_state.reader = SelectionReader.create()
    return _focus_state.reader


def _editor_pane(automation, focus):
    """Reject auxiliary Monaco inputs (terminal, search, peek, inline widgets)."""
    walker = automation.RawViewWalker
    node = focus
    pane = False
    editors = 0
    forbidden = {'peekview-widget', 'zone-widget', 'find-widget', 'suggest-widget',
                 'inline-chat', 'scm-input', 'terminal-instance', 'xterm', 'quick-input-widget'}
    for _ in range(32):
        if not node or node.CurrentProcessId != focus.CurrentProcessId:
            break
        names = set((node.CurrentClassName or '').split())
        if names & forbidden:
            return False
        editors += 'monaco-editor' in names
        if editors > 1:
            return False
        pane |= 'editor-instance' in names or node.CurrentAutomationId == 'workbench.parts.editor'
        if node.CurrentAutomationId == 'workbench.parts.editor':
            break
        node = walker.GetParentElement(node)
    return pane


def vscode_focus_identity(verify_pane=False):
    """Return only a UIA runtime identity. Never read a file name or text."""
    try:
        reader = _reader()
        focus = reader.automation.GetFocusedElement()
        if (not focus or not focus.CurrentHasKeyboardFocus or focus.CurrentIsPassword
                or not focus.CurrentIsEnabled or focus.CurrentControlType not in (50004, 50030)):
            return None
        if not set((focus.CurrentClassName or '').split()) & {'native-edit-context', 'inputarea'}:
            return None
        if verify_pane and not _editor_pane(reader.automation, focus):
            return None
        # When available, respect the provider's explicit read-only state.
        if verify_pane:
            try:
                pattern = focus.GetCurrentPattern(reader.api.UIA_TextPatternId)
                if pattern:
                    document = pattern.QueryInterface(reader.api.IUIAutomationTextPattern).DocumentRange
                    value = document.GetAttributeValue(reader.api.UIA_IsReadOnlyAttributeId)
                    if value is True or (type(value) is int and value == 1):
                        return None
            except Exception:
                pass  # The editor's own edit API remains responsible for write permission.
        identity = tuple(focus.GetRuntimeId())
        return identity if 0 < len(identity) <= 64 else None
    except Exception:
        return None


def route_snapshot(family, verify_pane=False):
    before = foreground_snapshot()
    if before is None:
        return None
    identity = vscode_focus_identity(verify_pane) if family == 'vscode' else ()
    if identity is None or foreground_snapshot() != before:
        return None
    return (*before, identity)


def _native_omnibox_identity(automation, focus, window, pid):
    """Accept only the native Chromium toolbar edit, not a document lookalike."""
    if (not focus or focus.CurrentClassName != 'OmniboxViewViews'
            or focus.CurrentControlType != 50004 or focus.CurrentProcessId != pid
            or not focus.CurrentHasKeyboardFocus or focus.CurrentIsPassword
            or not focus.CurrentIsEnabled):
        return None
    walker = automation.RawViewWalker
    node = focus
    toolbar = False
    for _ in range(24):
        if not node or node.CurrentProcessId != pid or node.CurrentControlType == 50030:
            return None
        if node.CurrentClassName in ('LocationBarView', 'ToolbarView'):
            toolbar = True
        if (node.CurrentNativeWindowHandle == window and
                (node.CurrentControlType == 50032 or node.CurrentClassName == 'Chrome_WidgetWin_1')):
            identity = tuple(focus.GetRuntimeId())
            return identity if toolbar and 0 < len(identity) <= 64 else None
        node = walker.GetParentElement(node)
    return None


def browser_omnibox_identity(window):
    """Metadata-only probe. No value, URL, selection text or clipboard is read."""
    try:
        before = foreground_snapshot()
        if not before or before[0] != window or window_family(window) != 'chromium':
            return None
        reader = _reader()
        focus = reader.automation.GetFocusedElement()
        identity = _native_omnibox_identity(reader.automation, focus, window, before[1])
        return identity if identity and foreground_snapshot() == before else None
    except Exception:
        return None


def browser_realbox_identity(window):
    """Identify a verified supported new-tab field, without editing it."""
    from system.realbox import focused_identity, SUPPORTED_BROWSERS
    try:
        before = foreground_snapshot()
        if not before or before[0] != window:
            return None
        executable = window_executable(window)
        if executable not in SUPPORTED_BROWSERS:
            return None
        reader = _reader()
        focus = reader.automation.GetFocusedElement()
        identity = focused_identity(reader, focus, executable)
        current = reader.automation.GetFocusedElement()
        return identity if (identity and current and reader.automation.CompareElements(focus, current)
                            and foreground_snapshot() == before) else None
    except Exception:
        return None
