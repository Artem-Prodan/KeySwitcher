from core.layouts import EN_TO_RU, RU_TO_EN


TRANSLATION_TABLES = {
    ("en", "ru"): EN_TO_RU,
    ("ru", "en"): RU_TO_EN,
}


def convert_text(
    text: str,
    source_layout: str,
    target_layout: str
) -> str:
    direction = (source_layout, target_layout)

    if direction not in TRANSLATION_TABLES:
        raise ValueError(
            f"Unsupported conversion: "
            f"{source_layout} -> {target_layout}"
        )

    translation_table = TRANSLATION_TABLES[direction]

    return text.translate(translation_table)