from core.converter import convert_text


def main():
    print("KeySwitcher")
    print("Available layouts: en, ru")

    source_layout = input("Source layout: ")
    target_layout = input("Target layout: ")
    text = input("Enter text: ")

    try:
        result = convert_text(
            text,
            source_layout,
            target_layout
        )

        print(f"Result: {result}")

    except ValueError as error:
        print(f"Error: {error}")


if __name__ == "__main__":
    main()