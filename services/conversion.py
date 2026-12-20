# Coordinates verified direct conversion and the optional legacy clipboard path.
import time
from enum import Enum
from dataclasses import dataclass
from threading import Lock

import win32gui

from services.direct_conversion import try_direct_conversion
from system.ui_automation import UnsafeSelection
from system.unicode_input import UnicodeInputError, InputVerificationError

from core.converter import convert_text

from system.clipboard import (
    ClipboardUnavailableError,
    UnsupportedClipboardFormatError,
    ClipboardConflictError,
    ClipboardRestoreError,
    ClipboardWriteRecoveredError,
    ClipboardWriteRecoveryError,
    save_clipboard_snapshot,
    read_clipboard_text_snapshot,
    set_clipboard_text,
    restore_clipboard,
    get_clipboard_sequence,
    wait_for_clipboard_change,
    require_clipboard_writer,
)

from system.keyboard_control import (
    copy_selection,
    paste_selection,
)


_operation_lock = Lock()


class ConversionStatus(Enum):
    SUCCESS = "success"
    BUSY = "busy"
    NO_ACTIVE_WINDOW = "no_active_window"
    WINDOW_CHANGED = "window_changed"
    COPY_TIMEOUT = "copy_timeout"
    NO_TEXT = "no_text"
    UNCHANGED_TEXT = "unchanged_text"
    INVALID_DIRECTION = "invalid_direction"
    CLIPBOARD_UNAVAILABLE = "clipboard_unavailable"
    UNSUPPORTED_FORMAT = "unsupported_format"
    CLIPBOARD_CONFLICT = "clipboard_conflict"
    RESTORE_FAILED = "restore_failed"
    SYSTEM_ERROR = "system_error"
    WRITE_FAILED = "write_failed"
    INPUT_SUBMITTED = "input_submitted"
    INPUT_VERIFIED = "input_verified"
    INPUT_FAILED = "input_failed"
    UNSAFE_SELECTION = "unsafe_selection"
    DIRECT_UNAVAILABLE = "direct_unavailable"


@dataclass(frozen=True)
class ConversionResult:
    status: ConversionStatus
    message: str

    @property
    def success(self) -> bool:
        return self.status in (ConversionStatus.SUCCESS, ConversionStatus.INPUT_SUBMITTED, ConversionStatus.INPUT_VERIFIED)


def perform_conversion(
    source_layout: str,
    target_layout: str,
    copy_timeout: float,
    paste_delay: float,
    expected_window: int | None = None,
    fallback_guard=None,
) -> ConversionResult:

    try:
        convert_text("", source_layout, target_layout)

    except ValueError:
        return ConversionResult(
            ConversionStatus.INVALID_DIRECTION,
            "Unsupported conversion direction."
        )

    target_window = win32gui.GetForegroundWindow()

    if not target_window:
        return ConversionResult(
            ConversionStatus.NO_ACTIVE_WINDOW,
            "No active window."
        )

    if expected_window is not None and target_window != expected_window:
        return ConversionResult(ConversionStatus.WINDOW_CHANGED, "Active window changed.")

    if fallback_guard is not None:
        fallback_guard()

    backup, previous_sequence = save_clipboard_snapshot()
    # Never copy user text until the original snapshot can be written back.
    require_clipboard_writer(backup)

    restore_sequence = None

    try:
        if win32gui.GetForegroundWindow() != target_window:
            return ConversionResult(
                ConversionStatus.WINDOW_CHANGED,
                "Active window changed before copying."
            )

        if get_clipboard_sequence() != previous_sequence:
            return ConversionResult(
                ConversionStatus.CLIPBOARD_CONFLICT,
                "Clipboard changed before copying."
            )

        if fallback_guard is not None:
            fallback_guard()

        copy_selection()

        if not wait_for_clipboard_change(
            previous_sequence,
            timeout=copy_timeout
        ):
            return ConversionResult(
                ConversionStatus.COPY_TIMEOUT,
                "Clipboard did not change after copying; no paste was submitted."
            )

        restore_sequence = get_clipboard_sequence()

        text, copied_sequence = read_clipboard_text_snapshot()

        if copied_sequence != restore_sequence:
            return ConversionResult(
                ConversionStatus.CLIPBOARD_CONFLICT,
                "Clipboard changed while reading."
            )

        if not text:
            return ConversionResult(
                ConversionStatus.NO_TEXT,
                "Clipboard does not contain selected text."
            )

        converted_text = convert_text(
            text,
            source_layout,
            target_layout
        )

        if converted_text == text:
            return ConversionResult(
                ConversionStatus.UNCHANGED_TEXT,
                "Selected text does not require conversion."
            )

        if win32gui.GetForegroundWindow() != target_window:
            return ConversionResult(
                ConversionStatus.WINDOW_CHANGED,
                "Active window changed before writing."
            )

        try:
            restore_sequence = set_clipboard_text(
                converted_text,
                expected_sequence=copied_sequence,
                recovery_data=backup
            )

        except ClipboardWriteRecoveredError as error:
            restore_sequence = None
            return ConversionResult(
                ConversionStatus.WRITE_FAILED,
                str(error)
            )

        except ClipboardWriteRecoveryError:
            # Never retry with a stale sequence after partial recovery.
            restore_sequence = None
            raise

        except ClipboardConflictError:
            raise

        except Exception as error:
            raise ClipboardRestoreError(
                "Clipboard write failed. "
                "Original clipboard may require recovery."
            ) from error

        if win32gui.GetForegroundWindow() != target_window:
            return ConversionResult(
                ConversionStatus.WINDOW_CHANGED,
                "Active window changed before pasting."
            )

        if get_clipboard_sequence() != restore_sequence:
            return ConversionResult(
                ConversionStatus.CLIPBOARD_CONFLICT,
                "Clipboard changed before pasting."
            )

        if fallback_guard is not None:
            fallback_guard()

        paste_selection()

        time.sleep(paste_delay)

        return ConversionResult(
            ConversionStatus.SUCCESS,
            "Clipboard paste submitted; editor result not verified."
        )

    finally:
        if restore_sequence is not None:

            try:
                restored = restore_clipboard(
                    backup,
                    expected_sequence=restore_sequence
                )

            except Exception as error:
                raise ClipboardRestoreError(
                    "Failed to restore original clipboard "
                    f"({type(error).__name__})."
                ) from error

            if not restored:
                raise ClipboardConflictError(
                    "Clipboard restoration skipped "
                    "to preserve newer contents."
                )


def convert_selection(
    source_layout: str,
    target_layout: str,
    copy_timeout: float = 2.0,
    paste_delay: float = 0.5,
    *,
    expected_window: int | None = None,
    direct_enabled: bool = True,
    allow_clipboard_fallback: bool = False,
    animation_delay_ms: int = 0,
    conversion_mode: str = "animated",
    omnibox_identity=None,
    realbox_identity=None,
) -> ConversionResult:

    if not _operation_lock.acquire(blocking=False):
        return ConversionResult(
            ConversionStatus.BUSY,
            "Another conversion is already running."
        )

    try:
        guard = None
        if conversion_mode not in ("animated", "instant"):
            raise UnsafeSelection("Invalid conversion mode.")
        if conversion_mode == "instant":
            direct_enabled = True
            allow_clipboard_fallback = False
        if omnibox_identity is not None or realbox_identity is not None:
            # Never use the clipboard for verified browser UI fields.
            direct_enabled = True
            allow_clipboard_fallback = False
        if direct_enabled:
            try:
                convert_text("", source_layout, target_layout)
            except ValueError:
                return ConversionResult(ConversionStatus.INVALID_DIRECTION, "Unsupported conversion direction.")
            window = win32gui.GetForegroundWindow()
            if not window:
                return ConversionResult(ConversionStatus.NO_ACTIVE_WINDOW, "No active window.")
            if expected_window is not None and window != expected_window:
                return ConversionResult(ConversionStatus.WINDOW_CHANGED, "Active window changed.")
            expected_window = window
            direct_options = {'delay_ms': animation_delay_ms}
            if conversion_mode == 'instant':
                direct_options['mode'] = conversion_mode
            if omnibox_identity is not None:
                direct_options['omnibox_identity'] = omnibox_identity
            if realbox_identity is not None:
                direct_options['realbox_identity'] = realbox_identity
            outcome = try_direct_conversion(source_layout, target_layout, window, **direct_options)
            if outcome.status != "fallback":
                return ConversionResult(ConversionStatus(outcome.status), outcome.message)
            if not allow_clipboard_fallback:
                return ConversionResult(ConversionStatus.DIRECT_UNAVAILABLE,
                    "Editor does not expose a verified selection; clipboard was not accessed.")
            guard = outcome.fallback_guard
            if guard is None:
                raise UnsafeSelection("Fallback lacks focus verification.")
        return perform_conversion(
            source_layout, target_layout, copy_timeout, paste_delay,
            expected_window=expected_window, fallback_guard=guard,
        )

    except UnsafeSelection as error:
        return ConversionResult(ConversionStatus.UNSAFE_SELECTION, str(error) or "Unsafe or changed selection.")

    except InputVerificationError as error:
        return ConversionResult(ConversionStatus.INPUT_FAILED, str(error) or "Editor did not confirm the expected text. Check the document; no automatic retry.")

    except UnicodeInputError as error:
        return ConversionResult(ConversionStatus.INPUT_FAILED, str(error) or "Input failed or was incomplete. Do not retry automatically.")

    except ClipboardUnavailableError:
        return ConversionResult(
            ConversionStatus.CLIPBOARD_UNAVAILABLE,
            "Clipboard is unavailable."
        )

    except UnsupportedClipboardFormatError as error:
        return ConversionResult(
            ConversionStatus.UNSUPPORTED_FORMAT,
            str(error)
        )

    except ClipboardConflictError as error:
        return ConversionResult(
            ConversionStatus.CLIPBOARD_CONFLICT,
            str(error)
        )

    except ClipboardRestoreError as error:
        return ConversionResult(
            ConversionStatus.RESTORE_FAILED,
            str(error)
        )

    except Exception as error:
        return ConversionResult(
            ConversionStatus.SYSTEM_ERROR,
            f"Unexpected system error: {type(error).__name__}"
        )

    finally:
        _operation_lock.release()