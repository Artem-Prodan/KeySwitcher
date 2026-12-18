"""Read-only routing probe. No document text, titles, runtime IDs or clipboard access."""
import time
from system.foreground_route import (focus_session, foreground_snapshot, window_family,
    _reader, _editor_pane, route_snapshot)


def main():
    print('Focus a disposable VS Code text editor within five seconds.')
    time.sleep(5)
    with focus_session():
        try:
            snapshot = foreground_snapshot()
            if not snapshot:
                print('Foreground snapshot unavailable.'); return
            family = window_family(snapshot[0]); print('Adapter family:', family or 'none')
            if family == 'vscode':
                reader = _reader(); element = reader.automation.GetFocusedElement()
                if element is None:
                    print('No UIA focused element.'); return
                print('Keyboard focused:', bool(element.CurrentHasKeyboardFocus))
                print('Editable control type:', element.CurrentControlType in (50004,50030))
                print('Known Monaco input:', bool(set((element.CurrentClassName or '').split()) & {'native-edit-context','inputarea'}))
                print('Verified main editor pane:', _editor_pane(reader.automation, element))
            print('Routing snapshot verified:', route_snapshot(family, verify_pane=True) is not None if family else False)
        except Exception as error:
            print('Routing probe unavailable:', type(error).__name__)
    print('No input or clipboard operations were performed.')


if __name__ == '__main__':
    main()
