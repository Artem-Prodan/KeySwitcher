"""Read-only probe for disposable browser search/address-field fixtures."""
import time
from system.foreground_route import (focus_session, foreground_snapshot, window_family,
    _reader, browser_omnibox_identity)
from system.ui_automation import SelectionUnavailable, UnsafeSelection


def main():
    print('Within five seconds focus the browser address bar, type and select ghbdtn. Do not press Enter.')
    time.sleep(5)
    with focus_session():
        try:
            snap = foreground_snapshot()
            if not snap or window_family(snap[0]) != 'chromium':
                print('No recognized Chromium foreground window.'); return
            reader = _reader()
            focus = reader.automation.GetFocusedElement()
            if not focus or focus.CurrentIsPassword or not focus.CurrentIsEnabled:
                print('Focused element is not eligible.'); return
            print('Focused class:', focus.CurrentClassName)
            print('Control type:', focus.CurrentControlType)
            print('Native toolbar verified:', bool(browser_omnibox_identity(snap[0])))
            walker = reader.automation.RawViewWalker
            node = focus
            for i in range(12):
                if not node or node.CurrentProcessId != focus.CurrentProcessId:
                    break
                print('Ancestor', i, 'class:', node.CurrentClassName, 'type:', node.CurrentControlType)
                node = walker.GetParentElement(node)
            try:
                selection = reader.read(focus)
                matches = selection.text == 'ghbdtn'
                print('Selection matches test fixture:', matches)
                if matches:
                    before, after = reader.document_context(selection)
                    for i, char in enumerate('ghbdtn'):
                        reader.character_range(selection.element, before + 'ghbdtn'[:i], char, 'ghbdtn'[i+1:] + after)
                    print('Verified exact character ranges: True')
            except (SelectionUnavailable, UnsafeSelection) as error:
                print('Selection/range unavailable:', str(error))
        except Exception as error:
            print('Probe stopped:', type(error).__name__)
    print('No keyboard input, clipboard operations or navigation performed.')


if __name__ == '__main__':
    main()
