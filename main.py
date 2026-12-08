from config.settings import load_settings

from services.conversion import convert_selection

from system.hotkey import (
    MODIFIER_KEYS,
    register_hotkey,
    unregister_hotkey,
    wait_for_hotkey,
    parse_modifiers,
    parse_key,
)

from system.keyboard_control import wait_for_keys_release


HOTKEY_ACTIONS = {
    1: "en_to_ru",
    2: "ru_to_en",
    3: "exit",
}


CONVERSION_DIRECTIONS = {
    "en_to_ru": ("en", "ru"),
    "ru_to_en": ("ru", "en"),
}


def main():
    registered_hotkeys = []

    try:
        settings = load_settings()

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

            print(
                f"Registered: {action} "
                f"({modifier_names} + {hotkey['key']})"
            )

        print("KeySwitcher is running.", flush=True)

        # Windows message loop.
        while True:
            hotkey_id = wait_for_hotkey()

            if hotkey_id is None:
                break

            print(
                f"[DEBUG] Hotkey received: {hotkey_id}",
                flush=True
            )

            action = HOTKEY_ACTIONS.get(hotkey_id)

            if action == "exit":
                break

            if action not in CONVERSION_DIRECTIONS:
                continue

            hotkey = hotkeys[action]

            # Wait for the registered keys to be released.
            keys = [parse_key(hotkey["key"])]

            for modifier in hotkey["modifiers"]:
                keys.extend(MODIFIER_KEYS[modifier])

            released = wait_for_keys_release(
                *keys,
                timeout=timing["key_release_timeout"]
            )

            if not released:
                print("Hotkey release timeout.")
                continue

            source, target = CONVERSION_DIRECTIONS[action]

            try:
                success = convert_selection(
                    source,
                    target,
                    copy_timeout=timing["copy_timeout"],
                    paste_delay=timing["paste_delay"]
                )

                if success:
                    print("Conversion completed.")
                else:
                    print("Conversion cancelled.")

            except Exception as error:
                print(f"Conversion error: {error}")

    except KeyboardInterrupt:
        pass

    except Exception as error:
        print(f"Application error: {error}")

    finally:
        for hotkey_id in registered_hotkeys:
            try:
                unregister_hotkey(hotkey_id)

            except OSError as error:
                print(f"Hotkey cleanup error: {error}")

        print("KeySwitcher stopped.")


if __name__ == "__main__":
    main()