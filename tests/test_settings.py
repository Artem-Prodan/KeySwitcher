import json
from copy import deepcopy

import pytest

from config import settings


@pytest.fixture
def config_path(tmp_path, monkeypatch):
    path = tmp_path / "settings.json"
    monkeypatch.setattr(settings, "SETTINGS_PATH", path)
    return path


@pytest.fixture
def config():
    """Each test receives independent defaults; never change the real config."""
    return deepcopy(settings.DEFAULT_SETTINGS)


def test_default_settings_are_valid():
    settings.validate_settings(settings.DEFAULT_SETTINGS)


def test_create_missing_settings(config_path):
    assert not config_path.exists()
    result = settings.load_settings()
    assert config_path.exists()
    assert result == settings.DEFAULT_SETTINGS


def test_load_custom_settings(config_path, config):
    config["hotkeys"]["en_to_ru"]["key"] = "0x78"
    config["timing"]["copy_timeout"] = 3.0
    settings.save_settings(config)
    assert settings.load_settings() == config


def test_save_settings(config_path, config):
    config["timing"]["paste_delay"] = 1.0
    settings.save_settings(config)
    assert json.loads(config_path.read_text(encoding="utf-8")) == config


def test_invalid_json(config_path):
    config_path.write_text("{ invalid json }", encoding="utf-8")
    assert settings.load_settings() == settings.DEFAULT_SETTINGS


def test_duplicate_hotkeys(config):
    config["hotkeys"]["ru_to_en"] = deepcopy(config["hotkeys"]["en_to_ru"])
    with pytest.raises(ValueError, match="Duplicate hotkey"):
        settings.validate_settings(config)


@pytest.mark.parametrize("path,value,message", [
    (("hotkeys", "en_to_ru", "modifiers"), ["unknown"], "Unknown modifier"),
    (("hotkeys", "en_to_ru", "modifiers"), ["ctrl", "ctrl"], "Duplicate modifier"),
    (("hotkeys", "en_to_ru", "key"), "0xFFF", "Invalid virtual-key"),
    (("hotkeys", "exit", "enabled"), False, "Exit hotkey"),
    (("logging", "level"), "UNKNOWN", "Invalid logging level"),
], ids=["unknown-modifier", "duplicate-modifier", "invalid-vk", "disabled-exit", "log-level"])
def test_invalid_setting(config, path, value, message):
    node = config
    for key in path[:-1]:
        node = node[key]
    node[path[-1]] = value
    with pytest.raises(ValueError, match=message):
        settings.validate_settings(config)


@pytest.mark.parametrize("value", [-1, 0, "2", True, float("inf"), float("nan")])
def test_invalid_timing(config, value):
    config["timing"]["copy_timeout"] = value
    with pytest.raises(ValueError, match="Invalid timing"):
        settings.validate_settings(config)


def test_default_settings_are_not_modified(config_path):
    loaded = settings.load_settings()
    loaded["timing"]["copy_timeout"] = 99
    assert settings.DEFAULT_SETTINGS["timing"]["copy_timeout"] == 2.0


def test_invalid_settings_file_is_preserved(config_path):
    invalid_content = "{ invalid json }"
    config_path.write_text(invalid_content, encoding="utf-8")
    settings.load_settings()
    assert config_path.read_text(encoding="utf-8") == invalid_content


def test_merge_partial_settings():
    result = settings.merge_settings(settings.DEFAULT_SETTINGS, {"timing": {"copy_timeout": 3.0}})
    assert result["timing"]["copy_timeout"] == 3.0
    assert result["timing"]["paste_delay"] == 0.5
    assert result["hotkeys"] == settings.DEFAULT_SETTINGS["hotkeys"]


def test_load_legacy_settings(config_path, config):
    del config["logging"]
    config["timing"]["copy_timeout"] = 3.0
    config_path.write_text(json.dumps(config), encoding="utf-8")
    result = settings.load_settings()
    assert result["timing"]["copy_timeout"] == 3.0
    assert result["logging"] == settings.DEFAULT_SETTINGS["logging"]


def test_merge_does_not_modify_defaults():
    result = settings.merge_settings(settings.DEFAULT_SETTINGS, {"timing": {"copy_timeout": 8.0}})
    result["timing"]["paste_delay"] = 10.0
    assert settings.DEFAULT_SETTINGS["timing"]["copy_timeout"] == 2.0
    assert settings.DEFAULT_SETTINGS["timing"]["paste_delay"] == 0.5


@pytest.mark.parametrize("level", ["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"])
def test_valid_log_level(config, level):
    config["logging"]["level"] = level
    settings.validate_settings(config)


@pytest.mark.parametrize("value", ["true", 1, None])
def test_invalid_file_logging_setting(config, value):
    config["logging"]["file_enabled"] = value
    with pytest.raises(ValueError, match="Invalid file logging"):
        settings.validate_settings(config)


@pytest.mark.parametrize("value", [-1, 0, True, 1.5])
@pytest.mark.parametrize("key,message", [
    ("max_bytes", "Invalid maximum log"),
    ("backup_count", "Invalid log backup"),
])
def test_invalid_log_limits(config, key, message, value):
    config["logging"][key] = value
    with pytest.raises(ValueError, match=message):
        settings.validate_settings(config)


@pytest.mark.parametrize("value", [[], "invalid", 123, None])
def test_invalid_root_object(config_path, value):
    config_path.write_text(json.dumps(value), encoding="utf-8")
    assert settings.load_settings() == settings.DEFAULT_SETTINGS


def test_legacy_config_defaults_to_clipboard_free(config_path, config):
    del config["conversion"]
    config_path.write_text(json.dumps(config), encoding="utf-8")
    assert settings.load_settings()["conversion"]["allow_clipboard_fallback"] is False


@pytest.mark.parametrize("value", ["true", 1, None])
def test_invalid_clipboard_fallback_setting(config, value):
    config["conversion"]["allow_clipboard_fallback"] = value
    with pytest.raises(ValueError, match="Invalid clipboard fallback"):
        settings.validate_settings(config)


@pytest.mark.parametrize("value", [-1, 151, True, 2.5, "25"])
def test_invalid_animation_delay(config, value):
    config["animation"]["delay_ms"] = value
    with pytest.raises(ValueError, match="Invalid animation"):
        settings.validate_settings(config)

@pytest.mark.parametrize("mode", ["animated", "instant"])
def test_conversion_mode(config, mode):
    config["animation"]["mode"] = mode
    settings.validate_settings(config)


def test_invalid_conversion_mode(config):
    config["animation"]["mode"] = "fast"
    with pytest.raises(ValueError, match="Invalid conversion mode"):
        settings.validate_settings(config)


def test_legacy_animation_defaults_to_animated(config_path, config):
    del config["animation"]["mode"]
    config_path.write_text(json.dumps(config), encoding="utf-8")
    assert settings.load_settings()["animation"]["mode"] == "animated"
