from unittest.mock import patch, call

import pytest
import pywintypes
import win32clipboard

from system.clipboard import (
    ClipboardError,
    ClipboardUnavailableError,
    ClipboardConflictError,
    ClipboardRestoreError,
    UnsupportedClipboardFormatError,
    open_clipboard,
    get_clipboard_formats,
    is_supported_format,
    save_native_snapshot,
    save_clipboard_snapshot,
    read_clipboard_text_snapshot,
    set_clipboard_text,
    restore_clipboard,
    wait_for_clipboard_change,
)


@pytest.fixture
def mocked_clipboard():
    with (
        patch("system.clipboard.win32clipboard.OpenClipboard") as open_,
        patch("system.clipboard.win32clipboard.CloseClipboard") as close,
        patch("system.clipboard.win32clipboard.EmptyClipboard") as empty,
        patch("system.clipboard.win32clipboard.SetClipboardData") as write,
        patch("system.clipboard.win32clipboard.SetClipboardText") as write_text,
        patch("system.clipboard.win32clipboard.GetClipboardData") as read,
        patch("system.clipboard.get_clipboard_formats") as formats,
        patch("system.clipboard.get_clipboard_sequence") as sequence,
        patch("system.clipboard.win32console.GetConsoleWindow") as window,
        patch(
            "system.clipboard.win32clipboard.IsClipboardFormatAvailable"
        ) as available,
    ):
        window.return_value = 100
        sequence.return_value = 10
        formats.return_value = [
            win32clipboard.CF_UNICODETEXT
        ]
        read.return_value = "Original clipboard"
        available.return_value = True

        yield {
            "open": open_,
            "close": close,
            "empty": empty,
            "write": write,
            "write_text": write_text,
            "read": read,
            "formats": formats,
            "sequence": sequence,
            "window": window,
            "available": available,
        }


def test_clipboard_format_enumeration():
    with patch(
        "system.clipboard.win32clipboard.EnumClipboardFormats",
        side_effect=[13, 1, 16, 0],
    ) as enum:

        assert get_clipboard_formats() == [13, 1, 16]

        assert enum.call_args_list == [
            call(0),
            call(13),
            call(1),
            call(16),
        ]


def test_duplicate_clipboard_format():
    with patch(
        "system.clipboard.win32clipboard.EnumClipboardFormats",
        side_effect=[13, 13],
    ):
        with pytest.raises(ClipboardError):
            get_clipboard_formats()


def test_clipboard_closed_after_error(mocked_clipboard):
    mocked_clipboard["formats"].side_effect = RuntimeError(
        "Clipboard error"
    )

    with pytest.raises(RuntimeError):
        save_native_snapshot()

    mocked_clipboard["close"].assert_called_once()


def test_clipboard_open_retry():
    error = pywintypes.error(
        5,
        "OpenClipboard",
        "Access denied"
    )

    with (
        patch(
            "system.clipboard.win32clipboard.OpenClipboard",
            side_effect=[error, None]
        ) as open_,
        patch("system.clipboard.time.sleep"),
    ):
        open_clipboard()

        assert open_.call_count == 2


def test_clipboard_open_timeout():
    error = pywintypes.error(
        5,
        "OpenClipboard",
        "Access denied"
    )

    with patch(
        "system.clipboard.win32clipboard.OpenClipboard",
        side_effect=error
    ):
        with pytest.raises(ClipboardUnavailableError):
            open_clipboard(timeout=0)


@pytest.mark.parametrize(
    "name",
    [
        "HTML Format",
        "Rich Text Format",
        "Chromium Web Custom MIME Data Format",
        "Chromium internal source RFH token",
        "PNG",
    ]
)
def test_supported_registered_format(name):
    with patch(
        "system.clipboard.get_format_name",
        return_value=name
    ):
        assert is_supported_format(0xC001)


@pytest.mark.parametrize(
    "name",
    [
        "DataObject",
        "Ole Private Data",
        "Unknown format",
    ]
)
def test_unsupported_registered_format(name):
    with patch(
        "system.clipboard.get_format_name",
        return_value=name
    ):
        assert not is_supported_format(0xC001)


def test_save_native_snapshot(mocked_clipboard):
    assert save_native_snapshot() == ({
        13: "Original clipboard"
    }, 10)

    mocked_clipboard["close"].assert_called_once()


def test_save_clipboard_snapshot(mocked_clipboard):
    data, sequence = save_clipboard_snapshot()

    assert data == {13: "Original clipboard"}
    assert sequence == 10


def test_read_text_snapshot(mocked_clipboard):
    text, sequence = read_clipboard_text_snapshot()

    assert text == "Original clipboard"
    assert sequence == 10


def test_missing_text_snapshot(mocked_clipboard):
    mocked_clipboard["available"].return_value = False

    text, sequence = read_clipboard_text_snapshot()

    assert text is None
    assert sequence == 10


def test_unsupported_format_preserves_clipboard(
    mocked_clipboard
):
    mocked_clipboard["formats"].return_value = [0xC001]

    with patch(
        "system.clipboard.get_format_name",
        return_value="DataObject"
    ):
        with pytest.raises(UnsupportedClipboardFormatError):
            save_native_snapshot()

    mocked_clipboard["empty"].assert_not_called()
    mocked_clipboard["close"].assert_called_once()


def test_write_clipboard(mocked_clipboard):
    mocked_clipboard["sequence"].side_effect = [
        10,
        15,
    ]

    sequence = set_clipboard_text(
        "Converted text",
        expected_sequence=10
    )

    assert sequence == 15

    mocked_clipboard["empty"].assert_called_once()

    mocked_clipboard["write_text"].assert_called_once_with(
        "Converted text",
        win32clipboard.CF_UNICODETEXT
    )

    mocked_clipboard["close"].assert_called_once()


def test_write_clipboard_conflict(mocked_clipboard):
    with pytest.raises(ClipboardConflictError):
        set_clipboard_text(
            "Converted text",
            expected_sequence=9
        )

    mocked_clipboard["empty"].assert_not_called()
    mocked_clipboard["write_text"].assert_not_called()


def test_restore_clipboard(mocked_clipboard):
    result = restore_clipboard(
        {13: "Original clipboard"},
        expected_sequence=10
    )

    assert result is True

    mocked_clipboard["empty"].assert_called_once()

    mocked_clipboard["write"].assert_called_once_with(
        13,
        "Original clipboard"
    )


def test_restore_clipboard_conflict(mocked_clipboard):
    result = restore_clipboard(
        {13: "Original clipboard"},
        expected_sequence=9
    )

    assert result is False

    mocked_clipboard["empty"].assert_not_called()
    mocked_clipboard["write"].assert_not_called()


def test_invalid_backup_preserves_clipboard(mocked_clipboard):
    with pytest.raises(ClipboardRestoreError):
        restore_clipboard(
            {13: b"Invalid Unicode data"}
        )

    mocked_clipboard["empty"].assert_not_called()


def test_partial_restore_attempts_all_formats(
    mocked_clipboard
):
    mocked_clipboard["write"].side_effect = [
        pywintypes.error(
            5,
            "SetClipboardData",
            "Access denied"
        ),
        None,
    ]

    with pytest.raises(ClipboardRestoreError):
        restore_clipboard({
            13: "Original clipboard",
            1: b"Original clipboard\x00",
        })

    assert mocked_clipboard["write"].call_count == 2

    mocked_clipboard["close"].assert_called_once()


def test_clipboard_change_detected():
    with (
        patch(
            "system.clipboard.get_clipboard_sequence",
            side_effect=[10, 10, 11]
        ),
        patch("system.clipboard.time.sleep"),
    ):
        assert wait_for_clipboard_change(10)


def test_clipboard_change_timeout():
    with patch(
        "system.clipboard.get_clipboard_sequence",
        return_value=10
    ):
        assert not wait_for_clipboard_change(
            10,
            timeout=0
        )

def test_write_sequence_is_read_after_closing(
    mocked_clipboard
):
    events = []

    def close_clipboard():
        events.append("close")

    def get_sequence():
        events.append("sequence")
        return 15

    mocked_clipboard["close"].side_effect = (
        close_clipboard
    )

    mocked_clipboard["sequence"].side_effect = (
        get_sequence
    )

    result = set_clipboard_text("Temporary text")

    assert result == 15

    assert events == [
        "close",
        "sequence",
    ]

def test_failed_write_recovers_before_close(mocked_clipboard):
    from system.clipboard import ClipboardWriteRecoveredError

    events = []
    mocked_clipboard["write_text"].side_effect = RuntimeError("Write failed")
    mocked_clipboard["write"].side_effect = lambda *args: events.append("restore")
    mocked_clipboard["close"].side_effect = lambda: events.append("close")

    with pytest.raises(ClipboardWriteRecoveredError):
        set_clipboard_text("Temporary", expected_sequence=10,
                           recovery_data={13: "Original"})

    assert events == ["restore", "close"]
    mocked_clipboard["write"].assert_called_once_with(13, "Original")


def test_failed_write_and_failed_recovery(mocked_clipboard):
    from system.clipboard import ClipboardWriteRecoveryError

    mocked_clipboard["write_text"].side_effect = RuntimeError("Write failed")
    mocked_clipboard["write"].side_effect = RuntimeError("Recovery failed")
    with pytest.raises(ClipboardWriteRecoveryError):
        set_clipboard_text("Temporary", expected_sequence=10,
                           recovery_data={13: "Original"})
    mocked_clipboard["close"].assert_called_once()


def test_hidden_owner_used_without_console(mocked_clipboard):
    from system.clipboard import clipboard_owner_window, require_clipboard_writer
    mocked_clipboard["window"].return_value = 0
    with (patch("system.clipboard.win32gui.CreateWindowEx", return_value=200),
          patch("system.clipboard.win32gui.DestroyWindow") as destroy,
          patch("system.clipboard.win32api.GetModuleHandle", return_value=1)):
        with clipboard_owner_window():
            require_clipboard_writer({13: "Original"})
            set_clipboard_text("Temporary")
            restore_clipboard({13: "Original"})
            assert mocked_clipboard["open"].call_args_list == [call(200)] * 3
            mocked_clipboard["window"].assert_not_called()
            destroy.assert_not_called()
        destroy.assert_called_once_with(200)


def test_no_owner_preflight_does_not_clear(mocked_clipboard):
    from system.clipboard import require_clipboard_writer
    mocked_clipboard["window"].return_value = 0
    with pytest.raises(ClipboardUnavailableError):
        require_clipboard_writer({13: "Original"})
    mocked_clipboard["empty"].assert_not_called()
    mocked_clipboard["open"].assert_not_called()


def test_protected_copied_format_not_read(mocked_clipboard):
    mocked_clipboard["formats"].return_value = [13, 0xC001]
    with patch("system.clipboard.get_format_name", side_effect=["Standard format 13", "EnterpriseDataProtectionId"]):
        with pytest.raises(UnsupportedClipboardFormatError):
            read_clipboard_text_snapshot()
    mocked_clipboard["read"].assert_not_called()
