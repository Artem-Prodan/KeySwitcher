from unittest.mock import patch

import pytest

from services.conversion import (
    convert_selection,
    ConversionStatus,
)

from system.clipboard import (
    ClipboardUnavailableError,
    UnsupportedClipboardFormatError,
    ClipboardConflictError,
    ClipboardRestoreError,
    ClipboardWriteRecoveredError,
    ClipboardWriteRecoveryError,
)


@pytest.fixture
def mocked_system():
    with (
        patch("services.conversion.save_clipboard_snapshot") as save,
        patch("services.conversion.require_clipboard_writer") as preflight,
        patch("services.conversion.restore_clipboard") as restore,
        patch("services.conversion.read_clipboard_text_snapshot") as read,
        patch("services.conversion.set_clipboard_text") as write,
        patch("services.conversion.get_clipboard_sequence") as sequence,
        patch("services.conversion.wait_for_clipboard_change") as wait,
        patch("services.conversion.copy_selection") as copy,
        patch("services.conversion.paste_selection") as paste,
        patch("services.conversion.win32gui.GetForegroundWindow") as window,
        patch("services.conversion.time.sleep") as sleep,
    ):
        save.return_value = (
            {13: "Original clipboard"},
            10
        )

        read.return_value = ("ghbdtn", 11)

        write.return_value = 12

        sequence.side_effect = [10, 11, 12]

        restore.return_value = True
        wait.return_value = True
        window.return_value = 100

        yield {
            "save": save,
            "preflight": preflight,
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
    result = convert_selection("en", "ru", direct_enabled=False)

    assert result.success
    assert result.status == ConversionStatus.SUCCESS

    mocked_system["save"].assert_called_once()
    mocked_system["copy"].assert_called_once()

    mocked_system["write"].assert_called_once_with(
        "привет",
        expected_sequence=11,
        recovery_data={13: "Original clipboard"}
    )

    mocked_system["paste"].assert_called_once()

    mocked_system["restore"].assert_called_once_with(
        {13: "Original clipboard"},
        expected_sequence=12
    )


def test_copy_timeout(mocked_system):
    mocked_system["wait"].return_value = False

    result = convert_selection("en", "ru", direct_enabled=False)

    assert result.status == ConversionStatus.COPY_TIMEOUT

    mocked_system["write"].assert_not_called()
    mocked_system["paste"].assert_not_called()
    mocked_system["restore"].assert_not_called()


def test_empty_selection(mocked_system):
    mocked_system["read"].return_value = (None, 11)

    result = convert_selection("en", "ru", direct_enabled=False)

    assert result.status == ConversionStatus.NO_TEXT

    mocked_system["paste"].assert_not_called()

    mocked_system["restore"].assert_called_once_with(
        {13: "Original clipboard"},
        expected_sequence=11
    )


def test_unchanged_text(mocked_system):
    mocked_system["read"].return_value = ("123", 11)

    result = convert_selection("en", "ru", direct_enabled=False)

    assert result.status == ConversionStatus.UNCHANGED_TEXT

    mocked_system["write"].assert_not_called()
    mocked_system["paste"].assert_not_called()
    mocked_system["restore"].assert_called_once()


def test_unsupported_clipboard_format(mocked_system):
    mocked_system["save"].side_effect = (
        UnsupportedClipboardFormatError(
            "Unsupported clipboard format"
        )
    )

    result = convert_selection("en", "ru", direct_enabled=False)

    assert result.status == ConversionStatus.UNSUPPORTED_FORMAT

    mocked_system["copy"].assert_not_called()
    mocked_system["write"].assert_not_called()
    mocked_system["paste"].assert_not_called()
    mocked_system["restore"].assert_not_called()


def test_active_window_changed(mocked_system):
    mocked_system["window"].side_effect = [
        100,
        100,
        200,
    ]

    result = convert_selection("en", "ru", direct_enabled=False)

    assert result.status == ConversionStatus.WINDOW_CHANGED

    mocked_system["write"].assert_not_called()
    mocked_system["paste"].assert_not_called()
    mocked_system["restore"].assert_called_once()


def test_no_active_window(mocked_system):
    mocked_system["window"].return_value = 0

    result = convert_selection("en", "ru", direct_enabled=False)

    assert result.status == ConversionStatus.NO_ACTIVE_WINDOW

    mocked_system["save"].assert_not_called()
    mocked_system["copy"].assert_not_called()


def test_invalid_conversion_direction(mocked_system):
    result = convert_selection("en", "unknown", direct_enabled=False)

    assert result.status == ConversionStatus.INVALID_DIRECTION

    mocked_system["save"].assert_not_called()


def test_clipboard_unavailable(mocked_system):
    mocked_system["save"].side_effect = (
        ClipboardUnavailableError(
            "Clipboard unavailable"
        )
    )

    result = convert_selection("en", "ru", direct_enabled=False)

    assert result.status == ConversionStatus.CLIPBOARD_UNAVAILABLE

    mocked_system["copy"].assert_not_called()


def test_clipboard_changed_before_copy(mocked_system):
    mocked_system["sequence"].side_effect = None
    mocked_system["sequence"].return_value = 99

    result = convert_selection("en", "ru", direct_enabled=False)

    assert result.status == ConversionStatus.CLIPBOARD_CONFLICT

    mocked_system["copy"].assert_not_called()
    mocked_system["restore"].assert_not_called()


def test_clipboard_changed_while_reading(mocked_system):
    mocked_system["read"].return_value = (
        "Different clipboard content",
        99
    )

    mocked_system["restore"].return_value = False

    result = convert_selection("en", "ru", direct_enabled=False)

    assert result.status == ConversionStatus.CLIPBOARD_CONFLICT

    mocked_system["write"].assert_not_called()
    mocked_system["paste"].assert_not_called()

    mocked_system["restore"].assert_called_once_with(
        {13: "Original clipboard"},
        expected_sequence=11
    )


def test_clipboard_changed_before_writing(mocked_system):
    mocked_system["write"].side_effect = (
        ClipboardConflictError(
            "Clipboard changed before writing"
        )
    )

    mocked_system["restore"].return_value = False

    result = convert_selection("en", "ru", direct_enabled=False)

    assert result.status == ConversionStatus.CLIPBOARD_CONFLICT

    mocked_system["paste"].assert_not_called()


def test_clipboard_changed_before_pasting(mocked_system):
    mocked_system["sequence"].side_effect = [
        10,
        11,
        99,
    ]

    mocked_system["restore"].return_value = False

    result = convert_selection("en", "ru", direct_enabled=False)

    assert result.status == ConversionStatus.CLIPBOARD_CONFLICT

    mocked_system["paste"].assert_not_called()


def test_clipboard_restoration_conflict(mocked_system):
    mocked_system["restore"].return_value = False

    result = convert_selection("en", "ru", direct_enabled=False)

    assert result.status == ConversionStatus.CLIPBOARD_CONFLICT

    mocked_system["paste"].assert_called_once()


def test_clipboard_restoration_failure(mocked_system):
    mocked_system["restore"].side_effect = (
        ClipboardRestoreError(
            "Restoration failed"
        )
    )

    result = convert_selection("en", "ru", direct_enabled=False)

    assert result.status == ConversionStatus.RESTORE_FAILED


def test_clipboard_restored_after_paste_error(mocked_system):
    mocked_system["paste"].side_effect = RuntimeError(
        "Paste failed"
    )

    result = convert_selection("en", "ru", direct_enabled=False)

    assert result.status == ConversionStatus.SYSTEM_ERROR

    mocked_system["restore"].assert_called_once_with(
        {13: "Original clipboard"},
        expected_sequence=12
    )


def test_clipboard_write_failure(mocked_system):
    mocked_system["write"].side_effect = RuntimeError(
        "Clipboard write failed"
    )

    result = convert_selection("en", "ru", direct_enabled=False)

    assert result.status == ConversionStatus.RESTORE_FAILED

    mocked_system["paste"].assert_not_called()


def test_busy_conversion(mocked_system):
    with patch(
        "services.conversion._operation_lock"
    ) as lock:

        lock.acquire.return_value = False

        result = convert_selection("en", "ru", direct_enabled=False)

        assert result.status == ConversionStatus.BUSY

        lock.release.assert_not_called()

    mocked_system["copy"].assert_not_called()


def test_lock_released_after_error(mocked_system):
    mocked_system["save"].side_effect = RuntimeError(
        "Unexpected error"
    )

    with patch(
        "services.conversion._operation_lock"
    ) as lock:

        lock.acquire.return_value = True

        result = convert_selection("en", "ru", direct_enabled=False)

        assert result.status == ConversionStatus.SYSTEM_ERROR

        lock.release.assert_called_once()

@pytest.mark.parametrize("error,status", [
    (ClipboardWriteRecoveredError("Recovered"), ConversionStatus.WRITE_FAILED),
    (ClipboardWriteRecoveryError("Recovery failed"), ConversionStatus.RESTORE_FAILED),
])
def test_in_session_recovery_does_not_restore_again(mocked_system, error, status):
    mocked_system["write"].side_effect = error
    result = convert_selection("en", "ru", direct_enabled=False)
    assert result.status == status
    mocked_system["paste"].assert_not_called()
    mocked_system["restore"].assert_not_called()


def test_writer_preflight_failure_never_copies(mocked_system):
    mocked_system["preflight"].side_effect = ClipboardUnavailableError("No owner")
    result = convert_selection("en", "ru", direct_enabled=False)
    assert result.status == ConversionStatus.CLIPBOARD_UNAVAILABLE
    mocked_system["copy"].assert_not_called()
    mocked_system["restore"].assert_not_called()


def test_protected_copied_text_never_pastes(mocked_system):
    mocked_system["read"].side_effect = UnsupportedClipboardFormatError("Protected clipboard format")
    result = convert_selection("en", "ru", direct_enabled=False)
    assert result.status == ConversionStatus.UNSUPPORTED_FORMAT
    mocked_system["write"].assert_not_called()
    mocked_system["paste"].assert_not_called()
    mocked_system["restore"].assert_called_once_with({13: "Original clipboard"}, expected_sequence=11)



def test_reverse_clipboard_conversion_restores_original(mocked_system):
    mocked_system["read"].return_value = ("привет", 11)
    result = convert_selection("ru", "en", direct_enabled=False)
    assert result.status == ConversionStatus.SUCCESS
    mocked_system["write"].assert_called_once_with(
        "ghbdtn", expected_sequence=11, recovery_data={13: "Original clipboard"}
    )
    mocked_system["restore"].assert_called_once_with(
        {13: "Original clipboard"}, expected_sequence=12
    )
