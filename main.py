import time

from services.conversion import convert_selection


def main():
    print("KeySwitcher")
    print("Available layouts: en, ru")

    source_layout = input("Source layout: ")
    target_layout = input("Target layout: ")

    print("Select text in another application.")
    print("Conversion will start in 5 seconds.")

    time.sleep(5)

    try:
        success = convert_selection(
            source_layout,
            target_layout
        )

        if success:
            print("Conversion completed.")
        else:
            print("Conversion was cancelled.")

    except Exception as error:
        print(f"Error: {error}")


if __name__ == "__main__":
    main()