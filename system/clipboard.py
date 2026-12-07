# Provides access to the Windows Clipboard API.
import time

import win32clipboard
import win32console


# Formats supported by the current prototype.
SUPPORTED_FORMATS = {
    win32clipboard.CF_UNICODETEXT,
    win32clipboard.CF_TEXT,
    win32clipboard.CF_OEMTEXT,
    win32clipboard.CF_LOCALE,
    win32clipboard.RegisterClipboardFormat("HTML Format"),
    win32clipboard.RegisterClipboardFormat("Rich Text Format"),
}


def get_clipboard_text() -> str | None:
    win32clipboard.OpenClipboard()

    try:
        if not win32clipboard.IsClipboardFormatAvailable(
            win32clipboard.CF_UNICODETEXT
        ):
            return None

        return win32clipboard.GetClipboardData(
            win32clipboard.CF_UNICODETEXT
        )

    finally:
        win32clipboard.CloseClipboard()


def set_clipboard_text(text: str) -> None:
    win32clipboard.OpenClipboard(
        win32console.GetConsoleWindow()
    )

    try:
        win32clipboard.EmptyClipboard()

        win32clipboard.SetClipboardText(
            text,
            win32clipboard.CF_UNICODETEXT
        )

    finally:
        win32clipboard.CloseClipboard()


def get_format_name(format_id: int) -> str:
    if format_id >= 0xC000:
        return win32clipboard.GetClipboardFormatName(
            format_id
        )

    return f"Standard format {format_id}"


# Must be called while the clipboard is open.
def get_clipboard_formats() -> list[int]:
    formats = []
    format_id = 0

    while True:
        format_id = win32clipboard.EnumClipboardFormats(
            format_id
        )

        if format_id == 0:
            break

        if format_id in formats:
            raise RuntimeError(
                f"Duplicate clipboard format: {format_id}"
            )

        formats.append(format_id)

    return formats


def save_clipboard() -> dict[int, str | bytes]:
    clipboard_data = {}

    win32clipboard.OpenClipboard()

    try:
        formats = get_clipboard_formats()

        for format_id in formats:
            format_name = get_format_name(format_id)

            if format_id not in SUPPORTED_FORMATS:
                raise RuntimeError(
                    f"Unsupported clipboard format: "
                    f"{format_name} ({format_id})"
                )

            data = win32clipboard.GetClipboardData(
                format_id
            )

            if not isinstance(data, (str, bytes)):
                raise RuntimeError(
                    f"Unsupported clipboard data: "
                    f"{format_name} ({format_id})"
                )

            clipboard_data[format_id] = data

        return clipboard_data

    finally:
        win32clipboard.CloseClipboard()


def restore_clipboard(
    clipboard_data: dict[int, str | bytes]
) -> None:
    win32clipboard.OpenClipboard(
        win32console.GetConsoleWindow()
    )

    try:
        win32clipboard.EmptyClipboard()

        for format_id, data in clipboard_data.items():
            win32clipboard.SetClipboardData(
                format_id,
                data
            )

    finally:
        win32clipboard.CloseClipboard()


def get_clipboard_sequence() -> int:
    return win32clipboard.GetClipboardSequenceNumber()


# Check clipboard state every 20 ms.
def wait_for_clipboard_change(
    previous_sequence: int,
    timeout: float = 2.0,
    poll_interval: float = 0.02
) -> bool:
    deadline = time.monotonic() + timeout

    while time.monotonic() < deadline:
        if get_clipboard_sequence() != previous_sequence:
            return True

        time.sleep(poll_interval)

    return False