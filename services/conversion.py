import time
from threading import Lock

import win32gui

from core.converter import convert_text

from system.clipboard import (
    get_clipboard_text,
    set_clipboard_text,
    save_clipboard,
    restore_clipboard,
    get_clipboard_sequence,
    wait_for_clipboard_change,
)

from system.keyboard_control import (
    copy_selection,
    paste_selection,
)


# helps handle multiple operation's conflicts
_operation_lock = Lock()


def convert_selection(
    source_layout: str,
    target_layout: str,
    copy_timeout: float = 2.0,
    paste_delay: float = 0.5
) -> bool:

    if not _operation_lock.acquire(blocking=False):
        return False

    try:
        # Validate the conversion direction.
        convert_text("", source_layout, target_layout)

        # Remember the active window.
        target_window = win32gui.GetForegroundWindow()

        if not target_window:
            return False

        # Save the original clipboard.
        backup = save_clipboard()
        previous_sequence = get_clipboard_sequence()

        restore_required = False

        try:
            if win32gui.GetForegroundWindow() != target_window:
                return False

            # Copy the selected text.
            copy_selection()

            if not wait_for_clipboard_change(
                previous_sequence,
                timeout=copy_timeout
            ):
                return False

            restore_required = True

            text = get_clipboard_text()

            if not text:
                return False

            # Convert the selected text.
            result = convert_text(
                text,
                source_layout,
                target_layout
            )

            if result == text:
                return False

            # Make sure the target window is still active.
            if win32gui.GetForegroundWindow() != target_window:
                return False

            # Place the converted text into the clipboard.
            set_clipboard_text(result)

            # Replace the selected text.
            paste_selection()

            # Give the target application time to paste.
            time.sleep(paste_delay)

            return True

        finally:
            if restore_required:
                restore_clipboard(backup)

    finally:
        _operation_lock.release()