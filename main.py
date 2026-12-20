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
from services.conversion_router import ConversionRouter
from system.foreground_route import route_snapshot, window_family, focus_session, worker_focus_session, browser_omnibox_identity, browser_realbox_identity

from system.hotkey import (
    MODIFIER_KEYS,
    register_hotkey,
    unregister_hotkey,
    wait_for_hotkey,
    poll_hotkey,
    discard_pending_hotkeys,
    parse_modifiers,
    parse_key,
)

from system.keyboard_control import wait_for_keys_release
from system.input_activity import activity_session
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
        with clipboard_owner_window(), focus_session(), activity_session() as activity:
            return run_engine(stop_event, activity)
    except Exception as error:
        logger = setup_logging(file_enabled=False)
        logger.error("Engine initialization or cleanup failed: %s", type(error).__name__)
        return 1


def run_engine(stop_event=None, activity=None):
    registered_hotkeys = []
    ipc = None
    router = None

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

        if activity is not None and activity.token() is not None:
            logger.info("Input activity monitor started; pointer movement is not an interruption.")
        else:
            logger.warning("Input activity monitor unavailable; using conservative input timestamp guard.")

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
            router = ConversionRouter(route_snapshot,
                {direction: hotkeys[direction]["enabled"] for direction in CONVERSION_DIRECTIONS},
                settings["animation"]["delay_ms"], mode=settings["animation"]["mode"])
            ipc = LocalIPC(settings, router=router, worker_context=worker_focus_session).start()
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

            # Adapter routes never fall back to keyboard or clipboard input.
            # Independently verified browser UI fields have their own native route.
            if router is not None and router.busy():
                logger.info("Adapter route busy; hotkey ignored.")
                continue
            if win32gui.GetForegroundWindow() != target_window:
                logger.warning("Foreground changed; hotkey cancelled.")
                continue
            try:
                family = window_family(target_window)
            except OSError:
                logger.warning("Foreground process could not be verified; hotkey cancelled.")
                continue
            omnibox = browser_omnibox_identity(target_window) if family == 'chromium' else None
            realbox = browser_realbox_identity(target_window) if family == 'chromium' and omnibox is None else None
            if family is not None and omnibox is None and realbox is None:
                if ipc is None or router is None:
                    logger.warning("Adapter route unavailable (%s).", family)
                    continue
                snapshot = route_snapshot(family, verify_pane=True)
                if not snapshot or snapshot[0] != target_window:
                    logger.warning("Adapter route focus unverified (%s).", family)
                    continue
                if not router.publish(family, action, snapshot):
                    logger.warning("Adapter route rejected (%s).", family)
                continue

            source, target = CONVERSION_DIRECTIONS[action]

            logger.debug("Conversion direction: %s", action)
            if omnibox is not None:
                logger.info("Native browser address-field route (experimental).")
            if realbox is not None:
                logger.info("Native browser new-tab search route (experimental).")
            result = convert_selection(
                source,
                target,
                copy_timeout=timing["copy_timeout"],
                paste_delay=timing["paste_delay"],
                expected_window=target_window,
                allow_clipboard_fallback=settings["conversion"]["allow_clipboard_fallback"] if omnibox is None and realbox is None else False,
                animation_delay_ms=settings["animation"]["delay_ms"],
                conversion_mode=settings["animation"]["mode"],
                omnibox_identity=omnibox,
                realbox_identity=realbox
            )

            if result.status in INFORMATIONAL_STATUSES:
                log = logger.info
            elif result.status in ERROR_STATUSES:
                log = logger.error
            else:
                log = logger.warning
            log("%s: %s (direction: %s)", result.status.value, result.message, action)
            if discard_pending_hotkeys():
                logger.info("Exit hotkey received during conversion.")
                break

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