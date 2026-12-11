"""Send plain Unicode text using Windows SendInput."""
import ctypes as C
import unicodedata

WORD = C.c_uint16
DWORD = C.c_uint32
LONG = C.c_int32
ULONG_PTR = C.c_size_t

class KEYBDINPUT(C.Structure):
    _fields_ = [('wVk', WORD), ('wScan', WORD), ('dwFlags', DWORD), ('time', DWORD), ('dwExtraInfo', ULONG_PTR)]

class MOUSEINPUT(C.Structure):
    _fields_ = [('dx', LONG), ('dy', LONG), ('mouseData', DWORD), ('dwFlags', DWORD), ('time', DWORD), ('dwExtraInfo', ULONG_PTR)]

class HARDWAREINPUT(C.Structure):
    _fields_ = [('uMsg', DWORD), ('wParamL', WORD), ('wParamH', WORD)]

class INPUT_UNION(C.Union):
    _fields_ = [('ki', KEYBDINPUT), ('mi', MOUSEINPUT), ('hi', HARDWAREINPUT)]

class INPUT(C.Structure):
    _anonymous_ = ('data',)
    _fields_ = [('type', DWORD), ('data', INPUT_UNION)]

class UnicodeInputError(RuntimeError):
    pass

def build_unicode_inputs(text: str):
    if not text or any(unicodedata.category(c) in {'Cc', 'Cs', 'Zl', 'Zp'} for c in text):
        raise ValueError('Expected non-empty single-line text without control characters.')
    encoded = text.encode('utf-16-le')
    units = [int.from_bytes(encoded[i:i+2], 'little') for i in range(0, len(encoded), 2)]
    if len(units) > 4096:
        raise ValueError('Text exceeds Unicode input limit.')
    events = (INPUT * (2 * len(units)))()
    for i, unit in enumerate(units):
        for offset, flags in enumerate((4, 6)):
            event = events[2*i + offset]
            event.type = 1  # INPUT_KEYBOARD
            event.ki = KEYBDINPUT(0, unit, flags, 0, 0)
    return events

def send_unicode_inputs(events) -> int:
    if not len(events):
        raise ValueError('No input events.')
    user32 = C.WinDLL('user32', use_last_error=True)
    state = user32.GetAsyncKeyState
    state.argtypes = [C.c_int]
    state.restype = C.c_short
    if any(state(key) & 0x8000 for key in (0x10, 0x11, 0x12, 0x5B, 0x5C)):
        raise UnicodeInputError('Modifier key is pressed; input cancelled.')
    send = user32.SendInput
    send.argtypes = [C.c_uint, C.POINTER(INPUT), C.c_int]
    send.restype = C.c_uint
    sent = send(len(events), events, C.sizeof(INPUT))
    if sent != len(events):
        raise UnicodeInputError(f'Input events submitted: {sent}/{len(events)}. Do not retry automatically.')
    return sent
