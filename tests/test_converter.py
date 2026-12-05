import pytest

from core.converter import convert_text


@pytest.mark.parametrize(
    "text, source, target, expected",
    [
        ("ghbdtn", "en", "ru", "привет"),
        ("руддщ", "ru", "en", "hello"),
        ("Vbh", "en", "ru", "Мир"),
        ("GHBDTN", "en", "ru", "ПРИВЕТ"),
        ("ПРИВЕТ", "ru", "en", "GHBDTN"),
        ("1234567890", "en", "ru", "1234567890"),
        ("[]{}", "en", "ru", "хъХЪ"),
        ("@#$", "en", "ru", '"№;'),
        ("`~", "en", "ru", "ёЁ"),
        ("\\|", "en", "ru", "\\/"),
        ("", "en", "ru", ""),
        ("   ", "en", "ru", "   "),
        ("ghbdtn\nvbh", "en", "ru", "привет\nмир"),
        ("ghbdtn\tvbh", "en", "ru", "привет\tмир"),
        ("ghbdtn 😊", "en", "ru", "привет 😊"),
        ("ghbdtn дела", "en", "ru", "привет дела"),
    ]
)
def test_convert_text(text, source, target, expected):
    assert convert_text(text, source, target) == expected


def test_unsupported_direction():
    with pytest.raises(ValueError):
        convert_text("hello", "en", "de")