import json
import math
from copy import deepcopy
from pathlib import Path


SETTINGS_PATH = Path(__file__).resolve().parent / "settings.json"


DEFAULT_SETTINGS = {
    "hotkeys": {
        "en_to_ru": {
            "enabled": True,
            "modifiers": ["ctrl", "shift"],
            "key": "0xE2",
        },
        "ru_to_en": {
            "enabled": True,
            "modifiers": ["ctrl", "alt"],
            "key": "0xE2",
        },
        "exit": {
            "enabled": True,
            "modifiers": ["ctrl", "shift"],
            "key": "0x7A",
        },
    },
    "timing": {
        "copy_timeout": 2.0,
        "paste_delay": 0.5,
        "key_release_timeout": 2.0,
    },
}


VALID_MODIFIERS = {"ctrl", "shift", "alt", "win"}


def validate_settings(settings: dict) -> None:
    registered_combinations = set()

    for action in DEFAULT_SETTINGS["hotkeys"]:
        hotkey = settings["hotkeys"][action]

        if not isinstance(hotkey["enabled"], bool):
            raise ValueError(f"Invalid enabled value: {action}")

        modifiers = hotkey["modifiers"]

        if not isinstance(modifiers, list) or not modifiers:
            raise ValueError(f"Invalid modifiers: {action}")

        if any(m not in VALID_MODIFIERS for m in modifiers):
            raise ValueError(f"Unknown modifier: {action}")

        if len(modifiers) != len(set(modifiers)):
            raise ValueError(f"Duplicate modifier: {action}")

        key = int(hotkey["key"], 0)

        if not 1 <= key <= 254:
            raise ValueError(f"Invalid virtual-key code: {action}")

        combination = (
            frozenset(modifiers),
            key,
        )

        if hotkey["enabled"]:
            if combination in registered_combinations:
                raise ValueError(
                    f"Duplicate hotkey: {action}"
                )

            registered_combinations.add(combination)

    if not settings["hotkeys"]["exit"]["enabled"]:
        raise ValueError("Exit hotkey must remain enabled.")

    for name in DEFAULT_SETTINGS["timing"]:
        value = settings["timing"][name]

        if (
            type(value) not in (int, float)
            or not math.isfinite(value)
            or value <= 0
        ):
            raise ValueError(f"Invalid timing value: {name}")


def save_settings(settings: dict) -> None:
    validate_settings(settings)

    SETTINGS_PATH.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    temporary_path = SETTINGS_PATH.with_suffix(".tmp")

    with temporary_path.open("w", encoding="utf-8") as file:
        json.dump(settings, file, indent=4)

    temporary_path.replace(SETTINGS_PATH)


def load_settings() -> dict:
    if not SETTINGS_PATH.exists():
        settings = deepcopy(DEFAULT_SETTINGS)
        save_settings(settings)

        return settings

    try:
        with SETTINGS_PATH.open(
            "r",
            encoding="utf-8"
        ) as file:
            settings = json.load(file)

        validate_settings(settings)

        return settings

    except (ValueError, KeyError, TypeError) as error:
        print(f"Invalid settings: {error}")
        print("Using default settings.")

        return deepcopy(DEFAULT_SETTINGS)