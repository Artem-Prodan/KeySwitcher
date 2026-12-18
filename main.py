# Application entry point and Windows hotkey message loop.
import sys
from threading import Event, Thread

import win32gui

from config.settings import load_settings

from services.conversion import (
    convert_selection,
    ConversionStatus,
)

from services.logging_setup import setup_logging
from services.local_ipc import LocalIPC

from system.hotkey import (
    MODIFIER_KEYS,
    register_hotkey,
    unregister_hotkey,
    wait_for_hotkey,
    poll_hotkey,
    parse_modifiers,
    parse_key,
)

from system.keyboard_control import wait_for_keys_release
from system.clipboard import clipboard_owner_window


HOTKEY_ACTIONS = {
    1: "en_to_ru",
    2: "ru_to_en",
    3: "exit",
}


CONVERSION_DIRECTIONS = {
    "en_to_ru": ("en", "ru"),
    "ru_to_en": ("ru", "en"),
}


INFORMATIONAL_STATUSES = {
    ConversionStatus.SUCCESS,
    ConversionStatus.INPUT_SUBMITTED,
    ConversionStatus.INPUT_VERIFIED,
    ConversionStatus.UNCHANGED_TEXT,
    ConversionStatus.NO_TEXT,
    ConversionStatus.COPY_TIMEOUT,
}


ERROR_STATUSES = {
    ConversionStatus.RESTORE_FAILED,
    ConversionStatus.INPUT_FAILED,
    ConversionStatus.SYSTEM_ERROR,
    ConversionStatus.INVALID_DIRECTION,
}


def main(stop_event=None):
    try:
        with clipboard_owner_window():
            return run_engine(stop_event)
    except Exception as error:
        logger = setup_logging(file_enabled=False)
        logger.error("Engine initialization or cleanup failed: %s", type(error).__name__)
        return 1


def run_engine(stop_event=None):
    registered_hotkeys = []
    ipc = None

    logger = setup_logging(file_enabled=False)

    try:
        settings = load_settings()

        logging_settings = settings["logging"]
        logger = setup_logging(
            level=logging_settings["level"],
            file_enabled=logging_settings["file_enabled"],
            max_bytes=logging_settings["max_bytes"],
            backup_count=logging_settings["backup_count"],
        )

        hotkeys = settings["hotkeys"]
        timing = settings["timing"]

        # Register enabled hotkeys.
        for hotkey_id, action in HOTKEY_ACTIONS.items():
            hotkey = hotkeys[action]

            if not hotkey["enabled"]:
                continue

            modifiers = parse_modifiers(
                hotkey["modifiers"]
            )

            key = parse_key(hotkey["key"])

            register_hotkey(
                hotkey_id,
                modifiers,
                key
            )

            registered_hotkeys.append(hotkey_id)

            modifier_names = " + ".join(
                hotkey["modifiers"]
            )

            logger.info(
                "Registered: %s (%s + %s)",
                action,
                modifier_names,
                hotkey["key"]
            )

        try:
            ipc = LocalIPC(settings).start()
            logger.info("Local adapter IPC started.")
        except (OSError, KeyError, RuntimeError) as error:
            logger.warning("Local adapter IPC unavailable: %s", type(error).__name__)

        logger.info("KeySwitcher is running.")
        if stop_event is not None:
            print("KEYSWITCHER_READY", flush=True)

        # Windows message loop.
        while True:
            if stop_event is None:
                hotkey_id = wait_for_hotkey()
                if hotkey_id is None:
                    break
            else:
                if stop_event.is_set():
                    break
                hotkey_id = poll_hotkey()
                if hotkey_id is None:
                    stop_event.wait(0.03)
                    continue

            logger.debug(
                "Hotkey received: %s",
                hotkey_id
            )

            action = HOTKEY_ACTIONS.get(hotkey_id)

            if action == "exit":
                logger.info("Exit hotkey received.")
                break

            if action not in CONVERSION_DIRECTIONS:
                logger.debug("Unknown hotkey ignored.")
                continue

            hotkey = hotkeys[action]

            if not hotkey["enabled"]:
                continue

            target_window = win32gui.GetForegroundWindow()
            if not target_window:
                continue

            keys = [parse_key(hotkey["key"])]

            for modifier_keys in MODIFIER_KEYS.values():
                keys.extend(modifier_keys)

            released = wait_for_keys_release(
                *keys,
                timeout=timing["key_release_timeout"]
            )

            if not released:
                logger.warning("Hotkey release timeout.")
                continue

            if stop_event is not None and stop_event.is_set():
                break

            source, target = CONVERSION_DIRECTIONS[action]

            logger.debug("Conversion direction: %s", action)
            result = convert_selection(
                source,
                target,
                copy_timeout=timing["copy_timeout"],
                paste_delay=timing["paste_delay"],
                expected_window=target_window,
                allow_clipboard_fallback=settings["conversion"]["allow_clipboard_fallback"],
                animation_delay_ms=settings["animation"]["delay_ms"]
            )

            if result.status in INFORMATIONAL_STATUSES:
                log = logger.info
            elif result.status in ERROR_STATUSES:
                log = logger.error
            else:
                log = logger.warning
            log("%s: %s (direction: %s)", result.status.value, result.message, action)

    except KeyboardInterrupt:
        logger.info("Application interrupted.")

    except Exception as error:
        logger.error(
            "Application error: %s",
            type(error).__name__
        )
        return 1

    finally:
        if ipc is not None:
            try:
                ipc.close()
            except OSError as error:
                logger.warning("Local adapter IPC cleanup failed: %s", type(error).__name__)
        for hotkey_id in registered_hotkeys:
            try:
                unregister_hotkey(hotkey_id)

            except OSError:
                logger.warning(
                    "Failed to unregister hotkey: %s",
                    hotkey_id
                )

        logger.info("KeySwitcher stopped.")


if __name__ == "__main__":
    if "--managed" in sys.argv:
        stop = Event()

        def watch_parent():
            try:
                sys.stdin.read()
            finally:
                stop.set()

        Thread(target=watch_parent, daemon=True).start()
        sys.exit(main(stop))
    sys.exit(main())