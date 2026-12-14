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


class InputVerificationError(UnicodeInputError):
    """The target document did not acknowledge the expected change."""


def normalize_line_endings(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n")


def build_notepad_input_steps(text: str):
    """Prepare one complete Unicode character or Enter per acknowledged step."""
    text = normalize_line_endings(text)
    if not text or len(text.encode("utf-16-le")) // 2 > 4096:
        raise ValueError("Text exceeds direct input limits.")
    steps = []
    for char in text:
        if char == "\n":
            events = (INPUT * 2)()
            for i, flags in enumerate((0, 2)):
                events[i].type = 1
                events[i].ki = KEYBDINPUT(0x0D, 0, flags, 0, 0)
        else:
            events = build_unicode_inputs(char)
        steps.append((char, events))
    return steps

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

def build_key_chord_inputs(*keys: int):
    """Build key-down events followed by reverse-order key-up events."""
    if not keys or len(set(keys)) != len(keys) or any(not 1 <= key <= 254 for key in keys):
        raise ValueError("Invalid key chord.")
    sequence = [(key, 0) for key in keys]
    sequence += [(key, 2) for key in reversed(keys)]
    events = (INPUT * len(sequence))()
    for event, (key, flags) in zip(events, sequence):
        event.type = 1
        event.ki = KEYBDINPUT(key, 0, flags, 0, 0)
    return events


def send_key_chord(*keys: int) -> int:
    return send_unicode_inputs(build_key_chord_inputs(*keys), additional_keys=keys)


def send_unicode_inputs(events, *, additional_keys=()) -> int:
    if not len(events):
        raise ValueError('No input events.')
    user32 = C.WinDLL('user32', use_last_error=True)
    state = user32.GetAsyncKeyState
    state.argtypes = [C.c_int]
    state.restype = C.c_short
    checked_keys = set((0x10, 0x11, 0x12, 0x5B, 0x5C)) | set(additional_keys)
    if any(state(key) & 0x8000 for key in checked_keys):
        raise UnicodeInputError('A required key or modifier is pressed; input cancelled.')
    send = user32.SendInput
    send.argtypes = [C.c_uint, C.POINTER(INPUT), C.c_int]
    send.restype = C.c_uint
    sent = send(len(events), events, C.sizeof(INPUT))
    if sent != len(events):
        # If a virtual-key chord was partly inserted, release any injected
        # keys whose matching key-up event was not accepted. Never retry C/V.
        down = []
        for event in events[:sent]:
            if event.type != 1 or not event.ki.wVk:
                continue
            key = event.ki.wVk
            if event.ki.dwFlags & 2:
                if key in down:
                    down.remove(key)
            elif key not in down:
                down.append(key)
        if down:
            releases = (INPUT * len(down))()
            for event, key in zip(releases, reversed(down)):
                event.type = 1
                event.ki = KEYBDINPUT(key, 0, 2, 0, 0)
            released = send(len(releases), releases, C.sizeof(INPUT))
            if released != len(releases):
                raise UnicodeInputError('Input was incomplete and injected key release failed.')
        raise UnicodeInputError(f'Input events submitted: {sent}/{len(events)}. Do not retry automatically.')
    return sent
