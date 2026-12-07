from unittest.mock import patch

import pytest

from services.conversion import convert_selection


@pytest.fixture
def mocked_system():
    with (
        patch("services.conversion.save_clipboard") as save,
        patch("services.conversion.restore_clipboard") as restore,
        patch("services.conversion.get_clipboard_text") as read,
        patch("services.conversion.set_clipboard_text") as write,
        patch("services.conversion.get_clipboard_sequence") as sequence,
        patch("services.conversion.wait_for_clipboard_change") as wait,
        patch("services.conversion.copy_selection") as copy,
        patch("services.conversion.paste_selection") as paste,
        patch("services.conversion.win32gui.GetForegroundWindow") as window,
        patch("services.conversion.time.sleep") as sleep,
    ):
        save.return_value = {13: "Original clipboard"}
        read.return_value = "ghbdtn"
        sequence.return_value = 1
        wait.return_value = True
        window.return_value = 100

        yield {
            "save": save,
            "restore": restore,
            "read": read,
            "write": write,
            "sequence": sequence,
            "wait": wait,
            "copy": copy,
            "paste": paste,
            "window": window,
            "sleep": sleep,
        }


def test_successful_conversion(mocked_system):
    assert convert_selection("en", "ru") is True

    mocked_system["save"].assert_called_once()
    mocked_system["copy"].assert_called_once()
    mocked_system["write"].assert_called_once_with("привет")
    mocked_system["paste"].assert_called_once()

    mocked_system["restore"].assert_called_once_with(
        {13: "Original clipboard"}
    )


def test_copy_timeout(mocked_system):
    mocked_system["wait"].return_value = False

    assert convert_selection("en", "ru") is False

    mocked_system["write"].assert_not_called()
    mocked_system["paste"].assert_not_called()
    mocked_system["restore"].assert_not_called()


def test_empty_selection(mocked_system):
    mocked_system["read"].return_value = None

    assert convert_selection("en", "ru") is False

    mocked_system["paste"].assert_not_called()
    mocked_system["restore"].assert_called_once()


def test_unchanged_text(mocked_system):
    mocked_system["read"].return_value = "123"

    assert convert_selection("en", "ru") is False

    mocked_system["write"].assert_not_called()
    mocked_system["paste"].assert_not_called()
    mocked_system["restore"].assert_called_once()


def test_clipboard_restored_after_error(mocked_system):
    mocked_system["write"].side_effect = RuntimeError(
        "Clipboard error"
    )

    with pytest.raises(RuntimeError):
        convert_selection("en", "ru")

    mocked_system["paste"].assert_not_called()
    mocked_system["restore"].assert_called_once()


def test_unsupported_clipboard_format(mocked_system):
    mocked_system["save"].side_effect = RuntimeError(
        "Unsupported clipboard format"
    )

    with pytest.raises(RuntimeError):
        convert_selection("en", "ru")

    mocked_system["copy"].assert_not_called()
    mocked_system["write"].assert_not_called()
    mocked_system["paste"].assert_not_called()


def test_active_window_changed(mocked_system):
    mocked_system["window"].side_effect = [
        100,
        100,
        200,
    ]

    assert convert_selection("en", "ru") is False

    mocked_system["write"].assert_not_called()
    mocked_system["paste"].assert_not_called()
    mocked_system["restore"].assert_called_once()