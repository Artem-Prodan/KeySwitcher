# Creates independent snapshots of supported OLE clipboard data.
import ctypes
import time
from contextlib import contextmanager
from dataclasses import dataclass

import pythoncom
import pywintypes
import win32clipboard


ole32 = ctypes.WinDLL("ole32")

ole32.OleUninitialize.argtypes = ()
ole32.OleUninitialize.restype = None


SUPPORTED_STANDARD_FORMATS = {
    1,   # CF_TEXT
    7,   # CF_OEMTEXT
    8,   # CF_DIB
    13,  # CF_UNICODETEXT
    16,  # CF_LOCALE
    17,  # CF_DIBV5
}


SUPPORTED_REGISTERED_FORMATS = {
    "HTML Format",
    "Rich Text Format",
    "Chromium Web Custom MIME Data Format",
    "Chromium internal source RFH token",
    "Chromium internal source URL",
    "UniformResourceLocatorW",
    "UniformResourceLocator",
    "PNG",
    "JFIF",
    "GIF",
    "CanIncludeInClipboardHistory",
    "CanUploadToCloudClipboard",
    "ExcludeClipboardContentFromMonitorProcessing",
}


PROTECTED_FORMATS = {
    "EnterpriseDataProtectionId",
}


INTERNAL_OLE_FORMATS = {
    "DataObject",
    "Ole Private Data",
}


MAX_SNAPSHOT_BYTES = 64 * 1024 * 1024

OLE_OPEN_TIMEOUT = 2.0
OLE_POLL_INTERVAL = 0.02

CLIPBRD_E_CANT_OPEN = 0x800401D0


class OleClipboardError(RuntimeError):
    """Base exception for OLE clipboard operations."""


class OleUnsupportedFormatError(OleClipboardError):
    """Raised when a format cannot be safely preserved."""


class OleClipboardConflictError(OleClipboardError):
    """Raised when the clipboard changes during extraction."""


class OleSnapshotSizeError(OleClipboardError):
    """Raised when a snapshot exceeds the configured limit."""


@dataclass(frozen=True)
class OleClipboardFormat:
    format_id: int
    name: str
    data: bytes


@dataclass(frozen=True)
class OleClipboardSnapshot:
    formats: tuple[OleClipboardFormat, ...]
    sequence: int

    @property
    def total_bytes(self) -> int:
        return sum(
            len(item.data)
            for item in self.formats
        )


@contextmanager
def ole_session():
    pythoncom.OleInitialize()

    try:
        yield

    finally:
        ole32.OleUninitialize()


def get_format_name(format_id: int) -> str:
    if format_id >= 0xC000:
        return win32clipboard.GetClipboardFormatName(
            format_id
        )

    return f"Standard format {format_id}"


def is_supported_format(
    format_id: int,
    format_name: str
) -> bool:

    if format_id in SUPPORTED_STANDARD_FORMATS:
        return True

    return format_name in SUPPORTED_REGISTERED_FORMATS


def extract_format(
    data_object,
    format_info
) -> OleClipboardFormat:

    format_id, target_device, aspect, index, medium_mask = (
        format_info
    )

    format_name = get_format_name(format_id)

    if format_name in PROTECTED_FORMATS:
        raise OleUnsupportedFormatError(
            f"Protected clipboard format: {format_name}"
        )

    if format_name in INTERNAL_OLE_FORMATS:
        raise OleUnsupportedFormatError(
            f"Internal OLE format: {format_name}"
        )

    if not is_supported_format(format_id, format_name):
        raise OleUnsupportedFormatError(
            f"Unsupported clipboard format: {format_name}"
        )

    if (
        target_device is not None
        or aspect != 1
        or index != -1
    ):
        raise OleUnsupportedFormatError(
            f"Unsupported format descriptor: {format_name}"
        )

    if not medium_mask & pythoncom.TYMED_HGLOBAL:
        raise OleUnsupportedFormatError(
            f"HGLOBAL unavailable: {format_name}"
        )

    requested_format = (
        format_id,
        target_device,
        aspect,
        index,
        pythoncom.TYMED_HGLOBAL,
    )

    medium = data_object.GetData(requested_format)

    try:
        if medium.tymed != pythoncom.TYMED_HGLOBAL:
            raise OleUnsupportedFormatError(
                f"Unexpected storage medium: {format_name}"
            )

        data = medium.data

        if not isinstance(data, bytes):
            raise OleUnsupportedFormatError(
                f"Unsupported data type: {format_name}"
            )

        return OleClipboardFormat(
            format_id=format_id,
            name=format_name,
            data=bytes(data)
        )

    finally:
        del medium

def get_ole_clipboard(
    timeout: float = OLE_OPEN_TIMEOUT,
    poll_interval: float = OLE_POLL_INTERVAL
):
    deadline = time.monotonic() + timeout

    while True:
        try:
            return pythoncom.OleGetClipboard()

        except pywintypes.com_error as error:
            hresult = error.hresult & 0xFFFFFFFF

            # Retry only when the clipboard cannot be opened.
            if hresult != CLIPBRD_E_CANT_OPEN:
                raise

            remaining = deadline - time.monotonic()

            if remaining <= 0:
                raise OleClipboardError(
                    "OLE clipboard is unavailable."
                ) from error

            time.sleep(
                min(poll_interval, remaining)
            )
            

def create_ole_snapshot() -> OleClipboardSnapshot:
    with ole_session():
        data_object = None
        enumerator = None

        try:
            initial_sequence = (
                win32clipboard.GetClipboardSequenceNumber()
            )

            data_object = get_ole_clipboard()

            enumerator = data_object.EnumFormatEtc(
                pythoncom.DATADIR_GET
            )

            formats = []
            seen_formats = set()
            total_bytes = 0

            while True:
                entries = enumerator.Next(1)

                if not entries:
                    break

                format_info = entries[0]
                format_id = format_info[0]

                if format_id in seen_formats:
                    raise OleUnsupportedFormatError(
                        f"Duplicate OLE format: {format_id}"
                    )

                item = extract_format(
                    data_object,
                    format_info
                )

                total_bytes += len(item.data)

                if total_bytes > MAX_SNAPSHOT_BYTES:
                    raise OleSnapshotSizeError(
                        "Clipboard snapshot exceeds size limit."
                    )

                formats.append(item)
                seen_formats.add(format_id)

            final_sequence = (
                win32clipboard.GetClipboardSequenceNumber()
            )

            if initial_sequence != final_sequence:
                raise OleClipboardConflictError(
                    "Clipboard changed during snapshot creation."
                )

            return OleClipboardSnapshot(
                formats=tuple(formats),
                sequence=final_sequence
            )

        except OleClipboardError:
            raise

        except Exception as error:
            raise OleClipboardError(
                f"OLE snapshot failed: {type(error).__name__}"
            ) from error

        finally:
            enumerator = None
            data_object = None