from unittest.mock import patch, call

import pytest

from system.clipboard import (
    get_clipboard_formats,
    save_clipboard,
)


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
        with pytest.raises(RuntimeError):
            get_clipboard_formats()


def test_clipboard_closed_after_error():
    with (
        patch(
            "system.clipboard.win32clipboard.OpenClipboard"
        ),
        patch(
            "system.clipboard.win32clipboard.CloseClipboard"
        ) as close,
        patch(
            "system.clipboard.get_clipboard_formats",
            side_effect=RuntimeError("Clipboard error"),
        ),
    ):
        with pytest.raises(RuntimeError):
            save_clipboard()

        close.assert_called_once()