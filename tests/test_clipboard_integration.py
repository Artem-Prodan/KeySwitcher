from unittest.mock import patch

import pytest

from system.clipboard import (
    ClipboardConflictError,
    UnsupportedClipboardFormatError,
    ClipboardError,
    prepare_ole_snapshot,
    save_clipboard_snapshot,
    save_ole_snapshot,
    is_restorable_format,
)

from system.ole_clipboard import (
    OleClipboardFormat,
    OleClipboardSnapshot,
    OleUnsupportedFormatError,
    OleClipboardConflictError,
    OleClipboardError,
)


UNICODE_FORMAT = 13
HTML_FORMAT = 0xC001
CHROMIUM_URL_FORMAT = 0xC002
PROTECTED_FORMAT = 0xC003


@pytest.fixture
def ole_snapshot():
    return OleClipboardSnapshot(
        formats=(
            OleClipboardFormat(
                format_id=UNICODE_FORMAT,
                name="Standard format 13",
                data="Original text\x00".encode(
                    "utf-16-le"
                ),
            ),
            OleClipboardFormat(
                format_id=HTML_FORMAT,
                name="HTML Format",
                data=b"<b>Original text</b>",
            ),
            OleClipboardFormat(
                format_id=CHROMIUM_URL_FORMAT,
                name="Chromium internal source URL",
                data=b"https://example.com\x00",
            ),
        ),
        sequence=10,
    )


@pytest.fixture
def mocked_clipboard(ole_snapshot):
    format_names = {
        UNICODE_FORMAT: "Standard format 13",
        HTML_FORMAT: "HTML Format",
        CHROMIUM_URL_FORMAT: "Chromium internal source URL",
        PROTECTED_FORMAT: "EnterpriseDataProtectionId",
    }

    with (
        patch(
            "system.clipboard.open_clipboard"
        ) as open_,
        patch(
            "system.clipboard.win32clipboard.CloseClipboard"
        ) as close,
        patch(
            "system.clipboard.get_clipboard_formats"
        ) as formats,
        patch(
            "system.clipboard.get_format_name",
            side_effect=lambda format_id: format_names.get(
                format_id,
                f"Standard format {format_id}"
            )
        ) as names,
        patch(
            "system.clipboard.get_clipboard_sequence",
            return_value=10
        ) as sequence,
        patch(
            "system.clipboard.create_ole_snapshot",
            return_value=ole_snapshot
        ) as create,
    ):
        formats.return_value = [
            UNICODE_FORMAT,
            HTML_FORMAT,
            CHROMIUM_URL_FORMAT,
        ]

        yield {
            "open": open_,
            "close": close,
            "formats": formats,
            "names": names,
            "sequence": sequence,
            "create": create,
        }


def test_native_snapshot_preferred():
    native_data = (
        {13: "Original text"},
        10,
    )

    with (
        patch(
            "system.clipboard.get_clipboard_sequence",
            return_value=10
        ),
        patch(
            "system.clipboard.save_native_snapshot",
            return_value=native_data
        ) as native,
        patch(
            "system.clipboard.save_ole_snapshot"
        ) as ole,
    ):
        result = save_clipboard_snapshot()

        assert result == native_data

        native.assert_called_once()
        ole.assert_not_called()


def test_ole_fallback_after_unsupported_format():
    ole_data = (
        {13: "Original text"},
        10,
    )

    with (
        patch(
            "system.clipboard.get_clipboard_sequence",
            return_value=10
        ),
        patch(
            "system.clipboard.save_native_snapshot",
            side_effect=UnsupportedClipboardFormatError(
                "Unsupported format"
            )
        ),
        patch(
            "system.clipboard.save_ole_snapshot",
            return_value=ole_data
        ) as ole,
    ):
        result = save_clipboard_snapshot()

        assert result == ole_data

        ole.assert_called_once_with(
            expected_sequence=10
        )


def test_native_system_error_is_not_retried_with_ole():
    with (
        patch(
            "system.clipboard.get_clipboard_sequence",
            return_value=10
        ),
        patch(
            "system.clipboard.save_native_snapshot",
            side_effect=ClipboardError(
                "Native clipboard failure"
            )
        ),
        patch(
            "system.clipboard.save_ole_snapshot"
        ) as ole,
    ):
        with pytest.raises(ClipboardError):
            save_clipboard_snapshot()

        ole.assert_not_called()


def test_prepare_ole_snapshot(
    ole_snapshot,
    mocked_clipboard
):
    result = prepare_ole_snapshot(ole_snapshot)

    assert result == {
        UNICODE_FORMAT: "Original text",
        HTML_FORMAT: b"<b>Original text</b>",
        CHROMIUM_URL_FORMAT: b"https://example.com\x00",
    }


def test_chromium_url_is_restorable(mocked_clipboard):
    assert is_restorable_format(CHROMIUM_URL_FORMAT)


def test_save_ole_snapshot(mocked_clipboard):
    data, sequence = save_ole_snapshot()

    assert sequence == 10

    assert data[UNICODE_FORMAT] == "Original text"

    assert data[HTML_FORMAT] == (
        b"<b>Original text</b>"
    )

    mocked_clipboard["create"].assert_called_once()


def test_native_session_closed_before_ole_access(
    mocked_clipboard
):
    original_snapshot = (
        mocked_clipboard["create"].return_value
    )

    def create_snapshot():
        mocked_clipboard["close"].assert_called_once()

        return original_snapshot

    mocked_clipboard["create"].side_effect = (
        create_snapshot
    )

    save_ole_snapshot()


def test_clipboard_changed_before_ole_fallback(
    mocked_clipboard
):
    with pytest.raises(ClipboardConflictError):
        save_ole_snapshot(
            expected_sequence=9
        )

    mocked_clipboard["create"].assert_not_called()


def test_clipboard_changed_during_ole_fallback(
    mocked_clipboard,
    ole_snapshot
):
    mocked_clipboard["create"].return_value = (
        OleClipboardSnapshot(
            formats=ole_snapshot.formats,
            sequence=11,
        )
    )

    with pytest.raises(ClipboardConflictError):
        save_ole_snapshot()


def test_protected_native_format_is_rejected(
    mocked_clipboard
):
    mocked_clipboard["formats"].return_value = [
        UNICODE_FORMAT,
        PROTECTED_FORMAT,
    ]

    with pytest.raises(
        UnsupportedClipboardFormatError,
        match="Protected clipboard format"
    ):
        save_ole_snapshot()

    mocked_clipboard["create"].assert_not_called()


def test_missing_native_format_is_rejected(
    mocked_clipboard
):
    mocked_clipboard["formats"].return_value = [
        UNICODE_FORMAT,
        HTML_FORMAT,
        CHROMIUM_URL_FORMAT,
        0xC005,
    ]

    with pytest.raises(
        UnsupportedClipboardFormatError,
        match="omitted clipboard formats"
    ):
        save_ole_snapshot()


def test_ole_unsupported_format_error(
    mocked_clipboard
):
    mocked_clipboard["create"].side_effect = (
        OleUnsupportedFormatError(
            "Unsupported OLE format"
        )
    )

    with pytest.raises(
        UnsupportedClipboardFormatError
    ):
        save_ole_snapshot()


def test_ole_conflict_error(mocked_clipboard):
    mocked_clipboard["create"].side_effect = (
        OleClipboardConflictError(
            "Clipboard changed"
        )
    )

    with pytest.raises(ClipboardConflictError):
        save_ole_snapshot()


def test_ole_system_error(mocked_clipboard):
    mocked_clipboard["create"].side_effect = (
        OleClipboardError(
            "OLE unavailable"
        )
    )

    with pytest.raises(ClipboardError):
        save_ole_snapshot()


def test_invalid_unicode_snapshot(mocked_clipboard):
    snapshot = OleClipboardSnapshot(
        formats=(
            OleClipboardFormat(
                format_id=UNICODE_FORMAT,
                name="Standard format 13",
                data=b"\x01",
            ),
        ),
        sequence=10,
    )

    with pytest.raises(
        ClipboardError,
        match="Invalid Unicode clipboard data"
    ):
        prepare_ole_snapshot(snapshot)