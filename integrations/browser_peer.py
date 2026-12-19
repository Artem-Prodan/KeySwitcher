"""Bind a native host to its actual Windows browser ancestor, not a JS claim."""
import ctypes
from ctypes import wintypes
import os
import re

BROWSERS = frozenset(('chrome.exe', 'msedge.exe', 'brave.exe', 'opera.exe', 'vivaldi.exe',
                      'chromium.exe', 'ccleanerbrowser.exe', 'avastbrowser.exe', 'avgbrowser.exe'))


def browser_chain(processes, pid):
    """Return host-to-browser PID chain, allowing only known launcher intermediates."""
    chain = []
    for _ in range(10):
        if pid in chain or pid not in processes or pid <= 0:
            return None
        parent, name = processes[pid]
        name = name.casefold()
        chain.append(pid)
        if name in BROWSERS:
            return tuple(chain) if len(chain) > 1 else None
        if name != 'cmd.exe' and not re.fullmatch(r'python(?:w|\d+(?:\.\d+)?)?\.exe', name):
            return None
        pid = parent
    return None


class _Entry(ctypes.Structure):
    _fields_ = [('dwSize', wintypes.DWORD), ('cntUsage', wintypes.DWORD),
                ('th32ProcessID', wintypes.DWORD), ('th32DefaultHeapID', ctypes.c_size_t),
                ('th32ModuleID', wintypes.DWORD), ('cntThreads', wintypes.DWORD),
                ('th32ParentProcessID', wintypes.DWORD), ('pcPriClassBase', wintypes.LONG),
                ('dwFlags', wintypes.DWORD), ('szExeFile', wintypes.WCHAR * 260)]


def _kernel():
    k = ctypes.WinDLL('kernel32', use_last_error=True)
    signatures = {
        'CreateToolhelp32Snapshot': ((wintypes.DWORD, wintypes.DWORD), wintypes.HANDLE),
        'Process32FirstW': ((wintypes.HANDLE, ctypes.POINTER(_Entry)), wintypes.BOOL),
        'Process32NextW': ((wintypes.HANDLE, ctypes.POINTER(_Entry)), wintypes.BOOL),
        'OpenProcess': ((wintypes.DWORD, wintypes.BOOL, wintypes.DWORD), wintypes.HANDLE),
        'CloseHandle': ((wintypes.HANDLE,), wintypes.BOOL),
        'WaitForSingleObject': ((wintypes.HANDLE, wintypes.DWORD), wintypes.DWORD),
        'GetProcessTimes': ((wintypes.HANDLE,) + (ctypes.POINTER(wintypes.FILETIME),) * 4, wintypes.BOOL),
    }
    for name, (args, result) in signatures.items():
        fn = getattr(k, name); fn.argtypes = args; fn.restype = result
    return k


def _snapshot(k):
    handle = k.CreateToolhelp32Snapshot(2, 0)  # TH32CS_SNAPPROCESS
    if not handle or handle == ctypes.c_void_p(-1).value:
        return {}
    try:
        entry = _Entry(); entry.dwSize = ctypes.sizeof(entry)
        result = {}
        ok = k.Process32FirstW(handle, ctypes.byref(entry))
        while ok:
            result[entry.th32ProcessID] = (entry.th32ParentProcessID, entry.szExeFile)
            ok = k.Process32NextW(handle, ctypes.byref(entry))
        return result
    finally:
        k.CloseHandle(handle)


def _creation(k, handle):
    times = [wintypes.FILETIME() for _ in range(4)]
    if not k.GetProcessTimes(handle, *(ctypes.byref(t) for t in times)):
        raise OSError('Process identity unavailable')
    return (times[0].dwHighDateTime << 32) | times[0].dwLowDateTime


class BrowserPeer:
    """Keep the verified browser process handle open; never rebind a live host."""
    def __init__(self):
        self.kernel = None
        self.handle = None
        self.browser_pid = None

    def pid(self):
        if self.handle and self.kernel.WaitForSingleObject(self.handle, 0) == 258:  # WAIT_TIMEOUT: alive
            return self.browser_pid
        return None

    def close(self):
        if self.handle:
            self.kernel.CloseHandle(self.handle)
            self.handle = None

    def __enter__(self):
        if os.name != 'nt':
            return self
        handles = []
        try:
            k = self.kernel = _kernel()
            chain = browser_chain(_snapshot(k), os.getpid())
            if not chain:
                return self
            previous = None
            for pid in chain:
                handle = k.OpenProcess(0x00101000, False, pid)  # SYNCHRONIZE | QUERY_LIMITED_INFORMATION
                if not handle:
                    return self
                handles.append(handle)
                created = _creation(k, handle)
                if previous is not None and created > previous:
                    return self  # PID reuse / stale parent link
                if k.WaitForSingleObject(handle, 0) != 258:
                    return self
                previous = created
            self.browser_pid = chain[-1]
            self.handle = handles.pop()
        except (OSError, AttributeError, ValueError):
            pass
        finally:
            for handle in handles:
                self.kernel.CloseHandle(handle)
        return self

    def __exit__(self, *_):
        self.close()
