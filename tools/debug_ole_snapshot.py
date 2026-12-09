# Tests restoration of independent OLE clipboard snapshots.
import time
import hashlib
import traceback

import win32clipboard

from system.clipboard import (
    clipboard_session,
    set_clipboard_text,
    get_clipboard_sequence,
    ClipboardConflictError,
)

from system.ole_clipboard import (
    create_ole_snapshot,
    OleClipboardError,
)


def calculate_checksums(snapshot) -> dict[int, str]:
    return {
        item.format_id: hashlib.sha256(
            item.data
        ).hexdigest()
        for item in snapshot.formats
    }


def prepare_snapshot(snapshot) -> dict[int, str | bytes]:
    prepared_data = {}

    for item in snapshot.formats:
        if item.format_id == win32clipboard.CF_UNICODETEXT:
            text = (
                item.data
                .decode("utf-16-le")
                .split("\x00", 1)[0]
            )

            prepared_data[item.format_id] = text

        else:
            prepared_data[item.format_id] = item.data

    return prepared_data


def restore_snapshot(
    prepared_data: dict[int, str | bytes],
    expected_sequence: int
) -> list[int]:

    failed_formats = []

    with clipboard_session(write=True):
        if get_clipboard_sequence() != expected_sequence:
            raise ClipboardConflictError(
                "Clipboard changed before restoration."
            )

        win32clipboard.EmptyClipboard()

        for format_id, data in prepared_data.items():
            try:
                win32clipboard.SetClipboardData(
                    format_id,
                    data
                )

            except Exception:
                failed_formats.append(format_id)

    return failed_formats

def compare_format_data(
    format_id: int,
    original: bytes,
    restored: bytes
) -> str:

    if original == restored:
        return "MATCH"

    # Ignore trailing null bytes in ANSI and OEM text.
    if format_id in {
        win32clipboard.CF_TEXT,
        win32clipboard.CF_OEMTEXT,
    }:
        if original.rstrip(b"\x00") == restored.rstrip(b"\x00"):
            return "EQUIVALENT"

    return "DIFFERENT"


def compare_snapshots(original, restored):
    restored_formats = {
        item.format_id: item
        for item in restored.formats
    }

    matches = 0
    equivalents = 0
    differences = 0
    missing = 0

    print("\nFormat comparison:")

    for item in original.formats:
        format_id = item.format_id

        if format_id not in restored_formats:
            status = "MISSING"
            missing += 1

        else:
            restored_item = restored_formats[format_id]

            status = compare_format_data(
                format_id,
                item.data,
                restored_item.data
            )

            if status == "MATCH":
                matches += 1

            elif status == "EQUIVALENT":
                equivalents += 1

            else:
                differences += 1

        print(f"  {item.name}: {status}")

        if status in {"DIFFERENT", "EQUIVALENT"}:
            print(
                f"    Original: {len(item.data)} bytes"
            )

            print(
                f"    Restored: "
                f"{len(restored_formats[format_id].data)} bytes"
            )

    original_ids = {
        item.format_id
        for item in original.formats
    }

    additional_formats = (
        restored_formats.keys() - original_ids
    )

    if additional_formats:
        print("\nAdditional formats:")

        for format_id in additional_formats:
            print(
                f"  {restored_formats[format_id].name}"
            )

    print("\nRestoration summary:")
    print(f"  Exact matches: {matches}")
    print(f"  Equivalent formats: {equivalents}")
    print(f"  Different formats: {differences}")
    print(f"  Missing formats: {missing}")

    preserved = matches + equivalents

    print(
        f"\nPreserved original formats: "
        f"{preserved}/{len(original.formats)}"
    )

    if differences == 0 and missing == 0:
        print("Snapshot restoration verified.")
    else:
        print("Snapshot restoration verification failed.")


def main():
    print("Copy disposable text from VS Code or a browser.")
    print("Snapshot creation will start in 5 seconds.")

    time.sleep(5)

    try:
        original_snapshot = create_ole_snapshot()

        prepared_data = prepare_snapshot(
            original_snapshot
        )

        if win32clipboard.CF_UNICODETEXT not in prepared_data:
            print("No Unicode text found. Test cancelled.")
            return

        print("\nOriginal snapshot created.")

        for item in original_snapshot.formats:
            print(
                f"  {item.name}: "
                f"{len(item.data)} bytes"
            )

        print(
            f"\nTotal size: "
            f"{original_snapshot.total_bytes} bytes"
        )

        original_checksums = calculate_checksums(
            original_snapshot
        )

        print("\nReplacing clipboard contents...")

        temporary_sequence = set_clipboard_text(
            "KeySwitcher temporary test content",
            expected_sequence=original_snapshot.sequence
        )

        try:
            if original_checksums == calculate_checksums(
                original_snapshot
            ):
                print("Independent snapshot verified.")

            else:
                print("Snapshot verification failed.")

        finally:
            print("\nRestoring all captured formats...")

            failed_formats = restore_snapshot(
                prepared_data,
                expected_sequence=temporary_sequence
            )

            if failed_formats:
                print(
                    f"Failed formats: {failed_formats}"
                )

            else:
                print("All captured formats written.")

        print("\nCreating verification snapshot...")

        restored_snapshot = create_ole_snapshot()

        compare_snapshots(
            original_snapshot,
            restored_snapshot
        )

        print("\nTest completed.")

    except OleClipboardError as error:
        print(f"\nOLE snapshot error: {error}")
        traceback.print_exc()

    except ClipboardConflictError as error:
        print(f"\nClipboard conflict: {error}")
        traceback.print_exc()

    except Exception as error:
        print(
            f"\nTest failed: "
            f"{type(error).__name__}: {error}"
        )
        traceback.print_exc()


if __name__ == "__main__":
    main()