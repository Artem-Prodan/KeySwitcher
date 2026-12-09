from unittest.mock import patch

import pytest
import pywintypes

from system.ole_clipboard import (
    get_ole_clipboard,
    OleClipboardError,
)


def create_clipboard_error():
    return pywintypes.com_error(
        -2147221040,
        "OpenClipboard failed",
        None,
        None
    )


def test_get_ole_clipboard_success():
    clipboard_object = object()

    with patch(
        "system.ole_clipboard.pythoncom.OleGetClipboard",
        return_value=clipboard_object
    ) as get_clipboard:

        result = get_ole_clipboard()

        assert result is clipboard_object

        get_clipboard.assert_called_once()


def test_get_ole_clipboard_retry():
    clipboard_object = object()

    with (
        patch(
            "system.ole_clipboard.pythoncom.OleGetClipboard",
            side_effect=[
                create_clipboard_error(),
                create_clipboard_error(),
                clipboard_object,
            ]
        ) as get_clipboard,
        patch(
            "system.ole_clipboard.time.sleep"
        ) as sleep,
    ):
        result = get_ole_clipboard()

        assert result is clipboard_object
        assert get_clipboard.call_count == 3
        assert sleep.call_count == 2


def test_get_ole_clipboard_timeout():
    with patch(
        "system.ole_clipboard.pythoncom.OleGetClipboard",
        side_effect=create_clipboard_error()
    ):
        with pytest.raises(
            OleClipboardError,
            match="OLE clipboard is unavailable"
        ):
            get_ole_clipboard(timeout=0)


def test_other_com_errors_are_not_retried():
    error = pywintypes.com_error(
        -2147467259,
        "Unspecified failure",
        None,
        None
    )

    with (
        patch(
            "system.ole_clipboard.pythoncom.OleGetClipboard",
            side_effect=error
        ) as get_clipboard,
        patch(
            "system.ole_clipboard.time.sleep"
        ) as sleep,
    ):
        with pytest.raises(pywintypes.com_error):
            get_ole_clipboard()

        get_clipboard.assert_called_once()
        sleep.assert_not_called()