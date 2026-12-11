"""Manual test using only exact disposable fixtures in Notepad."""
import time
import win32gui
from system.ui_automation import SelectionReader, SelectionUnavailable, UnsafeSelection
from system.unicode_input import build_unicode_inputs, send_unicode_inputs, UnicodeInputError
from core.converter import convert_text


def main():
    reader = SelectionReader.create()
    print('In Notepad, select exactly ghbdtn or руддщ or ghbdtn 😊.')
    print('Inspection starts in 5 seconds. Use disposable text only.')
    time.sleep(5)
    try:
        window = win32gui.GetForegroundWindow()
        if not window:
            raise UnsafeSelection('No active window.')
        selection = reader.read()
        if selection.element.CurrentClassName != 'RichEditD2DPT':
            raise UnsafeSelection('This test is limited to the tested Notepad control.')
        fixtures = {'ghbdtn': ('en', 'ru'), 'руддщ': ('ru', 'en'), 'ghbdtn 😊': ('en', 'ru')}
        if selection.text not in fixtures:
            raise UnsafeSelection('Selection does not match a test fixture.')
        events = build_unicode_inputs(convert_text(selection.text, *fixtures[selection.text]))
        reader.revalidate(selection)
        if win32gui.GetForegroundWindow() != window:
            raise UnsafeSelection('Active window changed.')
        count = send_unicode_inputs(events)
        print(f'Input events submitted: {count}/{len(events)}.')
        print('Verify the editor text manually. Clipboard was not accessed.')
    except (SelectionUnavailable, UnsafeSelection, UnicodeInputError) as error:
        print(f'Test stopped: {error}')
    except Exception as error:
        print(f'Test stopped: {type(error).__name__}.')

if __name__ == '__main__':
    main()
