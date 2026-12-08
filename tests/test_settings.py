import json
from copy import deepcopy

import pytest

from config import settings


@pytest.fixture
def config_path(tmp_path, monkeypatch):
    path = tmp_path / "settings.json"

    monkeypatch.setattr(
        settings,
        "SETTINGS_PATH",
        path
    )

    return path


def test_default_settings_are_valid():
    settings.validate_settings(
        settings.DEFAULT_SETTINGS
    )


def test_create_missing_settings(config_path):
    assert not config_path.exists()

    result = settings.load_settings()

    assert config_path.exists()
    assert result == settings.DEFAULT_SETTINGS


def test_load_custom_settings(config_path):
    custom_settings = deepcopy(
        settings.DEFAULT_SETTINGS
    )

    custom_settings["hotkeys"]["en_to_ru"]["key"] = "0x78"
    custom_settings["timing"]["copy_timeout"] = 3.0

    settings.save_settings(custom_settings)

    assert settings.load_settings() == custom_settings


def test_save_settings(config_path):
    custom_settings = deepcopy(
        settings.DEFAULT_SETTINGS
    )

    custom_settings["timing"]["paste_delay"] = 1.0

    settings.save_settings(custom_settings)

    with config_path.open("r", encoding="utf-8") as file:
        saved_settings = json.load(file)

    assert saved_settings == custom_settings


def test_invalid_json(config_path):
    config_path.write_text(
        "{ invalid json }",
        encoding="utf-8"
    )

    assert (
        settings.load_settings()
        == settings.DEFAULT_SETTINGS
    )


def test_duplicate_hotkeys():
    config = deepcopy(settings.DEFAULT_SETTINGS)

    config["hotkeys"]["ru_to_en"] = deepcopy(
        config["hotkeys"]["en_to_ru"]
    )

    with pytest.raises(ValueError, match="Duplicate hotkey"):
        settings.validate_settings(config)


def test_unknown_modifier():
    config = deepcopy(settings.DEFAULT_SETTINGS)

    config["hotkeys"]["en_to_ru"]["modifiers"] = [
        "unknown"
    ]

    with pytest.raises(ValueError, match="Unknown modifier"):
        settings.validate_settings(config)


def test_duplicate_modifier():
    config = deepcopy(settings.DEFAULT_SETTINGS)

    config["hotkeys"]["en_to_ru"]["modifiers"] = [
        "ctrl",
        "ctrl"
    ]

    with pytest.raises(ValueError, match="Duplicate modifier"):
        settings.validate_settings(config)


def test_invalid_virtual_key():
    config = deepcopy(settings.DEFAULT_SETTINGS)

    config["hotkeys"]["en_to_ru"]["key"] = "0xFFF"

    with pytest.raises(ValueError, match="Invalid virtual-key"):
        settings.validate_settings(config)


def test_disabled_exit_hotkey():
    config = deepcopy(settings.DEFAULT_SETTINGS)

    config["hotkeys"]["exit"]["enabled"] = False

    with pytest.raises(ValueError, match="Exit hotkey"):
        settings.validate_settings(config)


@pytest.mark.parametrize(
    "value",
    [-1, 0, "2", True, float("inf"), float("nan")]
)
def test_invalid_timing(value):
    config = deepcopy(settings.DEFAULT_SETTINGS)

    config["timing"]["copy_timeout"] = value

    with pytest.raises(ValueError, match="Invalid timing"):
        settings.validate_settings(config)


def test_default_settings_are_not_modified(config_path):
    loaded = settings.load_settings()

    loaded["timing"]["copy_timeout"] = 99

    assert (
        settings.DEFAULT_SETTINGS["timing"]["copy_timeout"]
        == 2.0
    )


def test_invalid_settings_file_is_preserved(config_path):
    invalid_content = "{ invalid json }"

    config_path.write_text(
        invalid_content,
        encoding="utf-8"
    )

    settings.load_settings()

    assert (
        config_path.read_text(encoding="utf-8")
        == invalid_content
    )