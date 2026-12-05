from core.layouts import (
    EN_NORMAL,
    EN_SHIFT,
    RU_NORMAL,
    RU_SHIFT,
    EN_LAYOUT,
    RU_LAYOUT,
    EN_TO_RU,
    RU_TO_EN,
)


def test_normal_layout_lengths():
    assert len(EN_NORMAL) == len(RU_NORMAL) == 47


def test_shift_layout_lengths():
    assert len(EN_SHIFT) == len(RU_SHIFT) == 47


def test_complete_layout_lengths():
    assert len(EN_LAYOUT) == len(RU_LAYOUT) == 94


def test_english_layout_unique_characters():
    assert len(EN_LAYOUT) == len(set(EN_LAYOUT))


def test_english_to_russian_mapping():
    assert EN_LAYOUT.translate(EN_TO_RU) == RU_LAYOUT


def test_unambiguous_round_trip():
    for en_char, ru_char in zip(EN_LAYOUT, RU_LAYOUT):
        if RU_LAYOUT.count(ru_char) == 1:
            converted = en_char.translate(EN_TO_RU)
            restored = converted.translate(RU_TO_EN)

            assert restored == en_char