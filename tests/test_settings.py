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


def test_merge_partial_settings():
    custom = {
        "timing": {
            "copy_timeout": 3.0
        }
    }

    result = settings.merge_settings(
        settings.DEFAULT_SETTINGS,
        custom
    )

    assert result["timing"]["copy_timeout"] == 3.0
    assert result["timing"]["paste_delay"] == 0.5

    assert result["hotkeys"] == (
        settings.DEFAULT_SETTINGS["hotkeys"]
    )


def test_load_legacy_settings(config_path):
    legacy_settings = deepcopy(
        settings.DEFAULT_SETTINGS
    )

    del legacy_settings["logging"]

    legacy_settings["timing"]["copy_timeout"] = 3.0

    config_path.write_text(
        json.dumps(legacy_settings),
        encoding="utf-8"
    )

    result = settings.load_settings()

    assert result["timing"]["copy_timeout"] == 3.0

    assert result["logging"] == (
        settings.DEFAULT_SETTINGS["logging"]
    )


def test_merge_does_not_modify_defaults():
    result = settings.merge_settings(
        settings.DEFAULT_SETTINGS,
        {
            "timing": {
                "copy_timeout": 8.0
            }
        }
    )

    result["timing"]["paste_delay"] = 10.0

    assert settings.DEFAULT_SETTINGS["timing"]["copy_timeout"] == 2.0
    assert settings.DEFAULT_SETTINGS["timing"]["paste_delay"] == 0.5


@pytest.mark.parametrize(
    "level",
    ["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]
)
def test_valid_log_level(level):
    config = deepcopy(settings.DEFAULT_SETTINGS)

    config["logging"]["level"] = level

    settings.validate_settings(config)


def test_invalid_log_level():
    config = deepcopy(settings.DEFAULT_SETTINGS)

    config["logging"]["level"] = "UNKNOWN"

    with pytest.raises(ValueError, match="Invalid logging level"):
        settings.validate_settings(config)


@pytest.mark.parametrize(
    "value",
    ["true", 1, None]
)
def test_invalid_file_logging_setting(value):
    config = deepcopy(settings.DEFAULT_SETTINGS)

    config["logging"]["file_enabled"] = value

    with pytest.raises(ValueError, match="Invalid file logging"):
        settings.validate_settings(config)


@pytest.mark.parametrize(
    "value",
    [-1, 0, True, 1.5]
)
def test_invalid_log_file_size(value):
    config = deepcopy(settings.DEFAULT_SETTINGS)

    config["logging"]["max_bytes"] = value

    with pytest.raises(ValueError, match="Invalid maximum log"):
        settings.validate_settings(config)


@pytest.mark.parametrize(
    "value",
    [-1, 0, True, 1.5]
)
def test_invalid_log_backup_count(value):
    config = deepcopy(settings.DEFAULT_SETTINGS)

    config["logging"]["backup_count"] = value

    with pytest.raises(ValueError, match="Invalid log backup"):
        settings.validate_settings(config)


@pytest.mark.parametrize(
    "value",
    [[], "invalid", 123, None]
)
def test_invalid_root_object(config_path, value):
    config_path.write_text(
        json.dumps(value),
        encoding="utf-8"
    )

    assert settings.load_settings() == (
        settings.DEFAULT_SETTINGS
    )


def test_legacy_config_defaults_to_clipboard_free(config_path):
    legacy = deepcopy(settings.DEFAULT_SETTINGS)
    del legacy['conversion']
    config_path.write_text(json.dumps(legacy), encoding='utf-8')
    assert settings.load_settings()['conversion']['allow_clipboard_fallback'] is False


@pytest.mark.parametrize('value', ['true', 1, None])
def test_invalid_clipboard_fallback_setting(value):
    config = deepcopy(settings.DEFAULT_SETTINGS)
    config['conversion']['allow_clipboard_fallback'] = value
    with pytest.raises(ValueError, match='Invalid clipboard fallback'):
        settings.validate_settings(config)


@pytest.mark.parametrize("value", [-1, 151, True, 2.5, "25"])
def test_invalid_animation_delay(value):
    config = deepcopy(settings.DEFAULT_SETTINGS)
    config["animation"]["delay_ms"] = value
    with pytest.raises(ValueError, match="Invalid animation"):
        settings.validate_settings(config)
