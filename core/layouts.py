# English (US) layout without Shift.
EN_NORMAL = (
    "`1234567890-="
    "qwertyuiop[]"
    "asdfghjkl;'\\"
    "zxcvbnm,./"
)

# English (US) layout with Shift.
EN_SHIFT = (
    "~!@#$%^&*()_+"
    "QWERTYUIOP{}"
    "ASDFGHJKL:\"|"
    "ZXCVBNM<>?"
)

# Russian layout without Shift.
RU_NORMAL = (
    "ё1234567890-="
    "йцукенгшщзхъ"
    "фывапролджэ\\"
    "ячсмитьбю."
)

# Russian layout with Shift.
RU_SHIFT = (
    'Ё!"№;%:?*()_+'
    "ЙЦУКЕНГШЩЗХЪ"
    "ФЫВАПРОЛДЖЭ/"
    "ЯЧСМИТЬБЮ,"
)

# Complete keyboard layouts.
EN_LAYOUT = EN_NORMAL + EN_SHIFT
RU_LAYOUT = RU_NORMAL + RU_SHIFT

# Character translation tables.
EN_TO_RU = str.maketrans(EN_LAYOUT, RU_LAYOUT)
RU_TO_EN = str.maketrans(RU_LAYOUT, EN_LAYOUT)