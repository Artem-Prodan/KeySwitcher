"""Read-only probe using the production UIA selection and range checks."""
import time

import win32gui

from core.converter import convert_text
from system.foreground_route import window_executable
from system.ui_automation import SelectionReader, SelectionUnavailable, UnsafeSelection


FIXTURE = 'ghbdtn'


def main():
    print('Select exactly ghbdtn in a disposable editable field.')
    print('Inspection starts in 5 seconds. No input or clipboard operations.')
    time.sleep(5)
    try:
        reader = SelectionReader.create()
        window = win32gui.GetForegroundWindow()
        focus = reader.automation.GetFocusedElement()
        if not window or not focus:
            raise UnsafeSelection('No focused editor.')
        if focus.CurrentIsPassword or not focus.CurrentIsEnabled or not focus.CurrentHasKeyboardFocus:
            raise UnsafeSelection('Focused element is not eligible.')
        print(f'Foreground executable: {window_executable(window)}')
        print(f'Focused class: {focus.CurrentClassName}')
        print(f'Native HWND available: {bool(focus.CurrentNativeWindowHandle)}')
        print(f'Focused control type: {focus.CurrentControlType}')
        selection = reader.read(focus)
        print(f'Provider class: {selection.element.CurrentClassName}')
        print('Provider is focus:', bool(reader.automation.CompareElements(focus, selection.element)))
        print('Matches expected test text:', selection.text == FIXTURE)
        if selection.text != FIXTURE:
            raise UnsafeSelection('Selection does not match the test fixture.')
        before, after = reader.document_context(selection)
        converted = convert_text(FIXTURE, 'en', 'ru')
        for index, (old, new) in enumerate(zip(FIXTURE, converted)):
            if old != new:
                reader.character_range(selection.element, before + FIXTURE[:index], old,
                                       FIXTURE[index + 1:] + after)
        current = reader.automation.GetFocusedElement()
        if (win32gui.GetForegroundWindow() != window or not current
                or not reader.automation.CompareElements(focus, current)):
            raise UnsafeSelection('Focus changed during inspection.')
        reader.revalidate(selection, expected_context=(before, after))
        print('PASS: Selection and all character boundaries verified.')
        print('Actual editing support must still be tested with the hotkey.')
    except (SelectionUnavailable, UnsafeSelection) as error:
        print(f'STOP: {error}')
    except Exception as error:
        print(f'STOP: {type(error).__name__}.')
    finally:
        print('No simulated input or clipboard operations were performed.')


if __name__ == '__main__':
    main()
