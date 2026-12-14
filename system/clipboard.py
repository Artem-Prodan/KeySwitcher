# Provides access to the Windows Clipboard API.
import time
from contextlib import contextmanager

import pywintypes
import win32clipboard
import win32console
import win32con
import win32api
import win32gui

from system.ole_clipboard import (
    create_ole_snapshot,
    OleClipboardError,
    OleUnsupportedFormatError,
    OleClipboardConflictError,
)


CLIPBOARD_OPEN_TIMEOUT = 1.0
CLIPBOARD_POLL_INTERVAL = 0.02

REGISTERED_FORMAT_MIN = 0xC000
REGISTERED_FORMAT_MAX = 0xFFFF

MAX_SNAPSHOT_BYTES = 64 * 1024 * 1024


SUPPORTED_FORMATS = {
    win32clipboard.CF_UNICODETEXT,
    win32clipboard.CF_TEXT,
    win32clipboard.CF_OEMTEXT,
    win32clipboard.CF_LOCALE,
    win32con.CF_DIB,
    win32con.CF_DIBV5,
}


SUPPORTED_REGISTERED_FORMATS = {
    "HTML Format",
    "Rich Text Format",
    "Chromium Web Custom MIME Data Format",
    "Chromium internal source RFH token",
    "PNG",
    "JFIF",
    "GIF",
    "CanIncludeInClipboardHistory",
    "CanUploadToCloudClipboard",
    "ExcludeClipboardContentFromMonitorProcessing",
}


# Additional formats verified through OLE snapshots.
OLE_REGISTERED_FORMATS = {
    "Chromium internal source URL",
    "UniformResourceLocatorW",
    "UniformResourceLocator",
}


PROTECTED_FORMATS = {
    "EnterpriseDataProtectionId",
}


class ClipboardError(RuntimeError):
    """Base exception for clipboard operations."""


class ClipboardUnavailableError(ClipboardError):
    """Raised when the clipboard cannot be opened."""


class UnsupportedClipboardFormatError(ClipboardError):
    """Raised when a format cannot be safely preserved."""


class ClipboardConflictError(ClipboardError):
    """Raised when clipboard contents change unexpectedly."""


class ClipboardRestoreError(ClipboardError):
    """Raised when clipboard restoration fails."""


class ClipboardWriteRecoveredError(ClipboardError):
    """Temporary write failed, but the original clipboard was restored."""


class ClipboardWriteRecoveryError(ClipboardRestoreError):
    """Temporary write and its in-session recovery failed."""


def open_clipboard(
    hwnd: int | None = None,
    timeout: float = CLIPBOARD_OPEN_TIMEOUT,
    poll_interval: float = CLIPBOARD_POLL_INTERVAL
) -> None:

    deadline = time.monotonic() + timeout

    while True:
        try:
            if hwnd is None:
                win32clipboard.OpenClipboard()

            else:
                win32clipboard.OpenClipboard(hwnd)

            return

        except pywintypes.error as error:
            remaining = deadline - time.monotonic()

            if remaining <= 0:
                raise ClipboardUnavailableError(
                    "Clipboard is unavailable."
                ) from error

            time.sleep(
                min(poll_interval, remaining)
            )


_owner_window = None


@contextmanager
def clipboard_owner_window():
    """Keep a non-visible owner window alive for the engine's lifetime."""
    global _owner_window
    if _owner_window is not None:
        raise RuntimeError("Clipboard owner is already initialized.")
    try:
        hwnd = win32gui.CreateWindowEx(
            0, "Static", "KeySwitcher clipboard owner", win32con.WS_POPUP,
            0, 0, 0, 0, 0, 0, win32api.GetModuleHandle(None), None,
        )
    except pywintypes.error as error:
        raise ClipboardUnavailableError("Cannot create clipboard owner window.") from error
    if not hwnd:
        raise ClipboardUnavailableError("Cannot create clipboard owner window.")
    _owner_window = hwnd
    try:
        yield hwnd
    finally:
        _owner_window = None
        win32gui.DestroyWindow(hwnd)


def require_clipboard_writer(clipboard_data):
    """Check ownership, opening and snapshot validity before Ctrl+C."""
    with clipboard_session(write=True):
        validate_restore_data(clipboard_data)


@contextmanager
def clipboard_session(write: bool = False):
    hwnd = None

    if write:
        hwnd = _owner_window or win32console.GetConsoleWindow()

        if not hwnd:
            raise ClipboardUnavailableError(
                "Clipboard owner window is unavailable."
            )

    open_clipboard(hwnd)

    try:
        yield

    finally:
        win32clipboard.CloseClipboard()


def set_clipboard_text(
    text: str,
    expected_sequence: int | None = None,
    recovery_data: dict[int, str | bytes] | None = None
) -> int:

    with clipboard_session(write=True):
        if expected_sequence is not None:
            if get_clipboard_sequence() != expected_sequence:
                raise ClipboardConflictError(
                    "Clipboard changed before writing."
                )

        if recovery_data is not None:
            validate_restore_data(recovery_data)

        win32clipboard.EmptyClipboard()

        try:
            win32clipboard.SetClipboardText(
                text,
                win32clipboard.CF_UNICODETEXT
            )
        except Exception as error:
            if recovery_data is None:
                raise

            # Recover before releasing exclusive clipboard access.
            try:
                write_restore_data(recovery_data)
            except Exception as recovery_error:
                raise ClipboardWriteRecoveryError(
                    "Temporary write and clipboard recovery failed."
                ) from recovery_error

            raise ClipboardWriteRecoveredError(
                "Temporary write failed; original clipboard restored."
            ) from error

    # Read the sequence after closing the clipboard.
    return get_clipboard_sequence()


def get_format_name(format_id: int) -> str:
    if REGISTERED_FORMAT_MIN <= format_id <= REGISTERED_FORMAT_MAX:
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
            raise ClipboardError(
                f"Duplicate clipboard format: {format_id}"
            )

        formats.append(format_id)

    return formats


def is_supported_format(format_id: int) -> bool:
    if format_id in SUPPORTED_FORMATS:
        return True

    if REGISTERED_FORMAT_MIN <= format_id <= REGISTERED_FORMAT_MAX:
        format_name = get_format_name(format_id)

        return format_name in SUPPORTED_REGISTERED_FORMATS

    return False


def is_restorable_format(format_id: int) -> bool:
    if is_supported_format(format_id):
        return True

    if REGISTERED_FORMAT_MIN <= format_id <= REGISTERED_FORMAT_MAX:
        return (
            get_format_name(format_id)
            in OLE_REGISTERED_FORMATS
        )

    return False


def validate_backup_data(
    format_id: int,
    data: str | bytes
) -> bool:

    if format_id == win32clipboard.CF_UNICODETEXT:
        return isinstance(data, str)

    return isinstance(data, bytes)


# Must be called while the clipboard is open.
def read_clipboard_formats() -> dict[int, str | bytes]:
    clipboard_data = {}
    total_bytes = 0

    formats = get_clipboard_formats()

    for format_id in formats:
        format_name = get_format_name(format_id)

        if format_name in PROTECTED_FORMATS:
            raise UnsupportedClipboardFormatError(
                f"Protected clipboard format: {format_name}"
            )

        if not is_supported_format(format_id):
            raise UnsupportedClipboardFormatError(
                f"Unsupported clipboard format: "
                f"{format_name} ({format_id})"
            )

        try:
            data = win32clipboard.GetClipboardData(
                format_id
            )

        except pywintypes.error as error:
            raise ClipboardError(
                f"Cannot read clipboard format: "
                f"{format_name} ({format_id})"
            ) from error

        if not validate_backup_data(format_id, data):
            raise UnsupportedClipboardFormatError(
                f"Unsupported clipboard data type: "
                f"{format_name} ({format_id})"
            )

        if isinstance(data, str):
            total_bytes += len(data.encode("utf-16-le"))

        else:
            total_bytes += len(data)

        if total_bytes > MAX_SNAPSHOT_BYTES:
            raise ClipboardError(
                "Clipboard snapshot exceeds size limit."
            )

        clipboard_data[format_id] = data

    return clipboard_data


def save_native_snapshot() -> tuple[
    dict[int, str | bytes],
    int
]:
    with clipboard_session():
        clipboard_data = read_clipboard_formats()
        sequence = get_clipboard_sequence()

        return clipboard_data, sequence


def prepare_ole_snapshot(snapshot) -> dict[int, str | bytes]:
    clipboard_data = {}

    for item in snapshot.formats:
        format_id = item.format_id

        if not is_restorable_format(format_id):
            raise UnsupportedClipboardFormatError(
                f"Cannot restore OLE format: {item.name}"
            )

        if format_id == win32clipboard.CF_UNICODETEXT:
            try:
                data = (
                    item.data
                    .decode("utf-16-le")
                    .split("\x00", 1)[0]
                )

            except UnicodeError as error:
                raise ClipboardError(
                    "Invalid Unicode clipboard data."
                ) from error

        else:
            data = item.data

        if not validate_backup_data(format_id, data):
            raise UnsupportedClipboardFormatError(
                f"Invalid OLE data type: {item.name}"
            )

        clipboard_data[format_id] = data

    return clipboard_data


def save_ole_snapshot(
    expected_sequence: int | None = None
) -> tuple[dict[int, str | bytes], int]:

    # Inspect native formats before using the OLE fallback.
    with clipboard_session():
        native_formats = set(get_clipboard_formats())

        for format_id in native_formats:
            format_name = get_format_name(format_id)

            if format_name in PROTECTED_FORMATS:
                raise UnsupportedClipboardFormatError(
                    f"Protected clipboard format: {format_name}"
                )

        initial_sequence = get_clipboard_sequence()

        if (
            expected_sequence is not None
            and initial_sequence != expected_sequence
        ):
            raise ClipboardConflictError(
                "Clipboard changed before OLE fallback."
            )

    try:
        snapshot = create_ole_snapshot()

    except OleUnsupportedFormatError as error:
        raise UnsupportedClipboardFormatError(
            str(error)
        ) from error

    except OleClipboardConflictError as error:
        raise ClipboardConflictError(
            str(error)
        ) from error

    except OleClipboardError as error:
        raise ClipboardError(
            "OLE clipboard snapshot failed."
        ) from error

    if snapshot.sequence != initial_sequence:
        raise ClipboardConflictError(
            "Clipboard changed during OLE fallback."
        )

    clipboard_data = prepare_ole_snapshot(snapshot)

    # Reject snapshots that omit original native formats.
    missing_formats = (
        native_formats - clipboard_data.keys()
    )

    if missing_formats:
        raise UnsupportedClipboardFormatError(
            f"OLE snapshot omitted clipboard formats: "
            f"{sorted(missing_formats)}"
        )

    return clipboard_data, snapshot.sequence


def save_clipboard_snapshot() -> tuple[
    dict[int, str | bytes],
    int
]:
    initial_sequence = get_clipboard_sequence()

    try:
        return save_native_snapshot()

    except UnsupportedClipboardFormatError:
        # The native clipboard session is already closed.
        return save_ole_snapshot(
            expected_sequence=initial_sequence
        )


def read_clipboard_text_snapshot() -> tuple[str | None, int]:
    with clipboard_session():
        text = None

        for format_id in get_clipboard_formats():
            name = get_format_name(format_id)
            if name in PROTECTED_FORMATS:
                raise UnsupportedClipboardFormatError(f"Protected clipboard format: {name}")

        if win32clipboard.IsClipboardFormatAvailable(
            win32clipboard.CF_UNICODETEXT
        ):
            text = win32clipboard.GetClipboardData(
                win32clipboard.CF_UNICODETEXT
            )

        return text, get_clipboard_sequence()


# Must be called while the clipboard is open.
def validate_restore_data(clipboard_data: dict[int, str | bytes]) -> None:
    # Validate all formats before clearing the clipboard.
    for format_id, data in clipboard_data.items():
        if not is_restorable_format(format_id):
            raise UnsupportedClipboardFormatError(
                f"Cannot restore format: {format_id}"
            )

        if not validate_backup_data(format_id, data):
            raise ClipboardRestoreError(
                f"Invalid backup data type: {format_id}"
            )



# Must be called while the clipboard is open.
def write_restore_data(clipboard_data: dict[int, str | bytes]) -> None:
    win32clipboard.EmptyClipboard()

    failed_formats = []

    for format_id, data in clipboard_data.items():
        try:
            win32clipboard.SetClipboardData(
                format_id,
                data
            )

        except (pywintypes.error, ValueError, TypeError):
            failed_formats.append(format_id)

    if failed_formats:
        raise ClipboardRestoreError(
            "Clipboard restoration was incomplete. "
            f"Failed formats: {failed_formats}"
        )


def restore_clipboard(
    clipboard_data: dict[int, str | bytes],
    expected_sequence: int | None = None
) -> bool:

    with clipboard_session(write=True):
        if expected_sequence is not None:
            if get_clipboard_sequence() != expected_sequence:
                return False

        validate_restore_data(clipboard_data)
        write_restore_data(clipboard_data)

    return True


def get_clipboard_sequence() -> int:
    return win32clipboard.GetClipboardSequenceNumber()


def wait_for_clipboard_change(
    previous_sequence: int,
    timeout: float = 2.0,
    poll_interval: float = 0.02
) -> bool:

    deadline = time.monotonic() + timeout

    while True:
        if get_clipboard_sequence() != previous_sequence:
            return True

        remaining = deadline - time.monotonic()

        if remaining <= 0:
            return False

        time.sleep(
            min(poll_interval, remaining)
        )