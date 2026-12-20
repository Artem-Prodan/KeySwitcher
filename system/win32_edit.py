"""Verified, clipboard-free conversion for focused classic Unicode Edit controls."""
import ctypes as C
from ctypes import wintypes as W
import time
from dataclasses import dataclass, field

from core.converter import convert_text
from system.foreground_route import foreground_snapshot

MAX_UNITS = 4096
MAX_SELECTION = 256
# Writable, unmasked, without automatic case/numeric conversion.
# ES_MULTILINE is permitted; state() still rejects line breaks and tabs.
FORBIDDEN_STYLES = 0x0008 | 0x0010 | 0x0020 | 0x0800 | 0x2000


class EditError(RuntimeError):
    pass


class EditEligibilityError(EditError):
    """Fixed metadata-only reason; never include field text or exception details."""

    def __init__(self, reason):
        super().__init__(reason)
        self.reason = reason


def units(text):
    return len(text.encode('utf-16-le')) // 2


def split_at(text, start, end):
    raw = text.encode('utf-16-le')
    if not 0 <= start <= end <= len(raw) // 2:
        raise EditError('Invalid native selection boundaries.')
    try:
        return tuple(part.decode('utf-16-le') for part in
                     (raw[:start*2], raw[start*2:end*2], raw[end*2:]))
    except UnicodeError as error:
        raise EditError('Selection splits a Unicode character.') from error


@dataclass(frozen=True)
class State:
    text: str = field(repr=False)
    start: int
    end: int


class NativeEdit:
    native_class = 'Edit'
    allow_line_breaks = False

    def __init__(self, window, focus, uia_guard):
        self.window = window
        self.hwnd = int(focus.CurrentNativeWindowHandle or 0)
        self.pid = int(focus.CurrentProcessId)
        self.uia_guard = uia_guard
        self.initial = foreground_snapshot()
        if not self.hwnd:
            raise EditEligibilityError('uia-native-hwnd-missing')
        if focus.CurrentControlType != 50004:
            raise EditEligibilityError('uia-control-type')
        if not self.initial:
            raise EditEligibilityError('foreground-snapshot-unavailable')
        if self.initial[0] != window:
            raise EditEligibilityError('foreground-window-mismatch')
        if self.initial[1] != self.pid:
            raise EditEligibilityError('foreground-pid-mismatch')
        if self.initial[2] != self.hwnd:
            raise EditEligibilityError('keyboard-hwnd-mismatch')
        self.user = C.WinDLL('user32', use_last_error=True)
        self._bind()
        self.guard()

    def _bind(self):
        u = self.user
        signatures = {
            'GetClassNameW': ((W.HWND, W.LPWSTR, C.c_int), C.c_int),
            'GetWindowLongW': ((W.HWND, C.c_int), W.LONG),
            'IsWindowUnicode': ((W.HWND,), W.BOOL),
            'IsWindowEnabled': ((W.HWND,), W.BOOL),
            'IsWindowVisible': ((W.HWND,), W.BOOL),
            'IsChild': ((W.HWND, W.HWND), W.BOOL),
            'GetWindowThreadProcessId': ((W.HWND, C.POINTER(W.DWORD)), W.DWORD),
            'SendMessageTimeoutW': ((W.HWND, W.UINT, C.c_size_t, C.c_ssize_t,
                                     W.UINT, W.UINT, C.POINTER(C.c_size_t)), C.c_ssize_t),
        }
        for name, (args, result) in signatures.items():
            fn = getattr(u, name); fn.argtypes = args; fn.restype = result

    def guard(self):
        try:
            self.uia_guard()
        except Exception as error:
            raise EditEligibilityError('uia-focus-guard-failed') from error
        if foreground_snapshot() != self.initial:
            raise EditEligibilityError('foreground-or-input-changed-before-check')
        u = self.user
        name = C.create_unicode_buffer(256)
        pid = W.DWORD()
        style = u.GetWindowLongW(self.hwnd, -16)
        if not style & 0x40000000:  # WS_CHILD
            raise EditEligibilityError('native-not-child-style')
        if not u.GetClassNameW(self.hwnd, name, len(name)):
            raise EditEligibilityError('native-class-unavailable')
        if name.value.casefold() != self.native_class.casefold():
            raise EditEligibilityError('native-class-mismatch')
        if not u.GetWindowThreadProcessId(self.hwnd, C.byref(pid)):
            raise EditEligibilityError('native-pid-unavailable')
        if pid.value != self.pid:
            raise EditEligibilityError('native-pid-mismatch')
        if not u.IsChild(self.window, self.hwnd):
            raise EditEligibilityError('native-not-foreground-descendant')
        if not u.IsWindowUnicode(self.hwnd):
            raise EditEligibilityError('native-not-unicode')
        if not u.IsWindowEnabled(self.hwnd):
            raise EditEligibilityError('native-disabled')
        if not u.IsWindowVisible(self.hwnd):
            raise EditEligibilityError('native-not-visible')
        if style & FORBIDDEN_STYLES:
            for bit, reason in ((0x0008, 'style-uppercase'),
                                (0x0010, 'style-lowercase'), (0x0020, 'style-password'),
                                (0x0800, 'style-readonly'), (0x2000, 'style-number')):
                if style & bit:
                    raise EditEligibilityError(reason)
            raise EditEligibilityError('style-forbidden')
        try:
            masked = self._message(0x00D2)  # EM_GETPASSWORDCHAR
        except EditError as error:
            raise EditEligibilityError('password-check-message-failed') from error
        if masked:
            raise EditEligibilityError('native-password-character')
        if foreground_snapshot() != self.initial:
            raise EditEligibilityError('foreground-or-input-changed-after-check')

    def _message(self, message, wparam=0, lparam=0):
        result = C.c_size_t()
        # Pointer-bearing messages here are system-defined below WM_USER.
        # RichEdit's EM_GETTEXTMODE is the sole additional, scalar-only query.
        if message >= 0x0400 and (message != 0x045A or wparam or lparam
                                  or self.native_class != 'RichEditD2DPT'):
            raise EditError('Unsupported native message.')
        if not self.user.SendMessageTimeoutW(self.hwnd, message, wparam, lparam,
                                               0x0001 | 0x0002 | 0x0020, 250,
                                               C.byref(result)):
            raise EditError('Native Edit message failed or timed out.')
        return result.value

    def _selection(self):
        value = self._message(0x00B0)  # EM_GETSEL; packed offsets, bounded below 65535.
        if value > 0xFFFFFFFF or value == 0xFFFFFFFF:
            raise EditError('Native selection is outside supported limits.')
        return value & 0xFFFF, value >> 16

    def state(self):
        self.guard()
        selection = self._selection()
        size = self._message(0x000E)  # WM_GETTEXTLENGTH
        if size > MAX_UNITS:
            raise EditError('Native Edit text exceeds supported limits.')
        buffer = C.create_unicode_buffer(MAX_UNITS + 1)
        count = self._message(0x000D, len(buffer), C.addressof(buffer))  # WM_GETTEXT
        text = buffer.value
        if (count != units(text) or count != size or self._selection() != selection
                or self._message(0x000E) != size
                or (not self.allow_line_breaks and any(c in text for c in '\r\n\t'))):
            raise EditError('Native Edit state could not be verified.')
        split_at(text, *selection)
        self.guard()
        return State(text, *selection)

    def select(self, start, end):
        self.guard()
        self._message(0x00B1, start, end)  # EM_SETSEL

    def replace(self, text):
        self.guard()
        buffer = C.create_unicode_buffer(text)
        self._message(0x00C2, 1, C.addressof(buffer))  # EM_REPLACESEL, undo enabled.


class NativeNotepadEdit(NativeEdit):
    """Use only the focused, plain-text RichEdit window in verified Notepad."""

    native_class = 'RichEditD2DPT'
    allow_line_breaks = True

    def guard(self):
        super().guard()
        # EM_GETTEXTMODE = WM_USER + 90; no cross-process pointers. Do not
        # replace spans in rich-text mode: EM_REPLACESEL inherits first-char style.
        if self._message(0x045A) & 3 != 1:  # TM_PLAINTEXT, not TM_RICHTEXT
            raise EditEligibilityError('notepad-plain-text-mode-unverified')
        if foreground_snapshot() != self.initial:
            raise EditEligibilityError('foreground-or-input-changed-after-check')


def convert_native_edit(editor, source, target, delay_ms, *, sleep=time.sleep, mode="animated"):
    """Return status/message; no retry or fallback after any uncertain operation."""
    submitted = 0
    try:
        if mode not in ("animated", "instant"):
            raise EditError("Invalid conversion mode.")
        initial = editor.state()
        prefix, selected, suffix = split_at(initial.text, initial.start, initial.end)
        if not selected:
            return 'no_text', 'No selected text.'
        if len(selected) > MAX_SELECTION:
            raise EditError('Native Edit selection exceeds supported limits.')
        converted = convert_text(selected, source, target)
        if selected == converted:
            return 'unchanged_text', 'Selected text does not require conversion.'
        if len(selected) != len(converted) or units(selected) != units(converted):
            raise EditError('Conversion changes native character boundaries.')
        steps = [(i, new) for i, (old, new) in enumerate(zip(selected, converted)) if old != new]
        if any(units(selected[i]) != units(new) or ord(new) < 32 or ord(new) == 127 for i, new in steps):
            raise EditError('Unsupported native replacement character.')
        if mode == "instant":
            if editor.state() != initial:
                raise EditError("Native Edit selection changed before replacement.")
            submitted += 1
            editor.replace(converted)
            caret = units(prefix + converted)
            if editor.state() != State(prefix + converted + suffix, caret, caret):
                raise EditError("Native Edit replacement not confirmed.")
            return "input_verified", "Native Win32 Edit instant conversion verified by the editor."
        current = selected
        expected = initial
        for i, new in steps:
            if editor.state() != expected:
                raise EditError('Native Edit document or selection changed.')
            start = units(prefix + current[:i]); end = start + units(current[i])
            editor.select(start, end)
            chosen = State(prefix + current + suffix, start, end)
            if editor.state() != chosen:
                raise EditError('Native Edit selection not confirmed.')
            if delay_ms:
                sleep(delay_ms / 1000)
            if editor.state() != chosen:
                raise EditError('Native Edit selection changed before replacement.')
            # Count before sending: a timeout does not establish that no write occurred.
            submitted += 1
            editor.replace(new)
            current = current[:i] + new + current[i+1:]
            caret = start + units(new)
            expected = State(prefix + current + suffix, caret, caret)
            if editor.state() != expected:
                raise EditError('Native Edit replacement not confirmed.')
        return 'input_verified', 'Native Win32 Edit conversion verified by the editor.'
    except Exception:
        if submitted:
            return 'input_failed', 'Native Win32 Edit conversion interrupted; check the field. No retry or fallback.'
        return 'unsafe_selection', 'Native Win32 Edit selection could not be verified; no replacement submitted.'
