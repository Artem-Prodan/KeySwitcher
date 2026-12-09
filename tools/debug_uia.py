# Inspects selected text through Windows UI Automation.
import time

from comtypes.client import (
    CreateObject,
    GetModule,
)


def main():
    GetModule("UIAutomationCore.dll")

    from comtypes.gen import UIAutomationClient as UIA

    automation = CreateObject(
        UIA.CUIAutomation,
        interface=UIA.IUIAutomation
    )

    print("Select disposable text in an editor.")
    print("Inspection will start in 5 seconds.")

    time.sleep(5)

    try:
        element = automation.GetFocusedElement()

        if not element:
            print("No focused element.")
            return

        print("\nFocused element information:")
        print(f"Class: {element.CurrentClassName}")
        print(f"Control type: {element.CurrentControlType}")
        print(f"Process ID: {element.CurrentProcessId}")
        print(f"Is enabled: {element.CurrentIsEnabled}")
        print(f"Is password: {element.CurrentIsPassword}")

        if element.CurrentIsPassword:
            print("Password control. Inspection cancelled.")
            return

        pattern = element.GetCurrentPattern(
            UIA.UIA_TextPatternId
        )

        if not pattern:
            print("TextPattern is unavailable.")
            return

        text_pattern = pattern.QueryInterface(
            UIA.IUIAutomationTextPattern
        )

        selection = text_pattern.GetSelection()

        print(f"\nSelection count: {selection.Length}")

        if selection.Length == 0:
            print("No text selection.")
            return

        for index in range(selection.Length):
            text_range = selection.GetElement(index)

            text = text_range.GetText(-1)

            print(f"\nSelection {index + 1}:")
            print(f"Text length: {len(text)}")
            print(
                "Matches expected test text:",
                text == "ghbdtn"
            )

        print("\nInspection completed.")
        print("Clipboard was not accessed.")

    except Exception as error:
        print(
            f"Inspection failed: "
            f"{type(error).__name__}: {error}"
        )


if __name__ == "__main__":
    main()