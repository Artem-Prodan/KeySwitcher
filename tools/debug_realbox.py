"""Read-only inspection of a disposable new-tab search fixture.
Never print field contents, names, arbitrary IDs or selection text.
An explicit disposable-fixture option reports sanitized document locations only.
"""
import argparse
import re
import time
from urllib.parse import urlsplit

PROBE_VERSION = '2026.12.20-r3'
FIXTURE = 'ghbdtn'
MAX_NODES = 24
NTP_URLS = frozenset({
    'chrome://newtab', 'chrome://newtab/',
    'chrome://new-tab-page', 'chrome://new-tab-page/',
    'edge://newtab', 'edge://newtab/',
    'edge://new-tab-page', 'edge://new-tab-page/',
})


def ntp_kind(value):
    if not isinstance(value, str) or not value:
        return 'unavailable'
    if value in NTP_URLS:
        return 'known-new-tab'
    return 'other'



def ntp_detail(value):
    """Report fixed categories, never print a URL, query, title or arbitrary ID."""
    if ntp_kind(value) != 'other':
        return ntp_kind(value)
    try:
        parsed = urlsplit(value)
        if parsed.scheme in ('chrome', 'edge', 'ccleaner', 'ccleanerbrowser', 'chrome-search', 'chrome-untrusted', 'browser', 'chrome-extension'):
            host = parsed.hostname
            known_host = host if host in ('newtab', 'new-tab-page', 'local-ntp', 'new-tab', 'startpage') else 'other'
            known_path = 'root' if parsed.path in ('', '/') else 'local-ntp-html' if parsed.path == '/local-ntp.html' else 'other'
            return f'internal:{parsed.scheme}:{known_host}:{known_path}'
        if parsed.scheme == 'https' and parsed.hostname in ('ntp.msn.com', 'ntp.msn.cn'):
            return 'msn-ntp:' + ('edge-ntp' if parsed.path == '/edge/ntp' else 'other-path')
        if parsed.scheme == 'about':
            return 'about:' + (parsed.path if parsed.path in ('blank', 'newtab') else 'other')
        return 'web-document' if parsed.scheme in ('http', 'https') else 'unclassified'
    except (ValueError, TypeError):
        return 'unclassified'


def sanitized_location(value):
    """Opt-in for the disposable fixture: never reveal query, fragment or credentials.

    File paths, opaque identifiers, malformed URLs and non-URL strings are
    deliberately not printed. The user can review this diagnostic locally.
    """
    if not isinstance(value, str) or not value or len(value) > 4096:
        return 'unavailable'
    try:
        parsed = urlsplit(value)
        if parsed.scheme == 'about' and parsed.path in ('blank', 'newtab'):
            return 'about:' + parsed.path
        if (parsed.scheme in ('file', 'data', 'javascript', 'blob') or not parsed.hostname
                or parsed.username is not None or parsed.password is not None):
            return 'redacted-or-not-a-hierarchical-url'
        if (not re.fullmatch(r'[a-z][a-z0-9+.-]{0,40}', parsed.scheme)
                or not re.fullmatch(r'[a-zA-Z0-9.-]{1,253}', parsed.hostname)
                or not re.fullmatch(r'[a-zA-Z0-9._/-]{0,160}', parsed.path)):
            return 'redacted-or-not-a-hierarchical-url'
        port = '' if parsed.port is None else ':' + str(parsed.port)
        return parsed.scheme + '://' + parsed.hostname + port + parsed.path
    except (ValueError, TypeError):
        return 'redacted-or-not-a-hierarchical-url'


def inspect_document_locations(reader, focus):
    """Print locations for document ancestors after explicit fixture verification."""
    walker = reader.automation.RawViewWalker
    node = focus
    count = 0
    for _ in range(24):
        if not node:
            break
        if node.CurrentControlType == 50030:
            value = get_pattern(reader, node, 'ValuePattern')
            raw = value.CurrentValue if value is not None else None
            print(f'Document ancestor {count} location:', sanitized_location(raw))
            count += 1
        if node.CurrentControlType == 50032:
            break
        node = walker.GetParentElement(node)
    if not count:
        print('Document ancestor location: unavailable')


def fixture_verified(reader, focus):
    """Check only the known test selection; never echo it."""
    pattern = get_pattern(reader, focus, 'TextPattern')
    if pattern is None:
        return False
    ranges = pattern.GetSelection()
    return bool(ranges and ranges.Length == 1 and
                ranges.GetElement(0).GetText(len(FIXTURE) + 1) == FIXTURE)


def get_pattern(reader, element, name):
    try:
        pattern = element.GetCurrentPattern(getattr(reader.api, 'UIA_' + name + 'Id'))
        if pattern:
            return pattern.QueryInterface(getattr(reader.api, 'IUIAutomation' + name))
    except Exception:
        pass
    return None


def children(reader, focus):
    """Bounded traversal within the focused subtree; never search the page."""
    walker = reader.automation.RawViewWalker
    queue = [(focus, 0)]
    seen = 0
    while queue and seen < MAX_NODES:
        node, depth = queue.pop(0)
        seen += 1
        if not node or node.CurrentProcessId != focus.CurrentProcessId:
            continue
        yield node, depth
        if depth >= 3 or node.CurrentControlType in (50030, 50032):
            continue
        child = walker.GetFirstChildElement(node)
        while child and len(queue) + seen < MAX_NODES:
            queue.append((child, depth + 1))
            child = walker.GetNextSiblingElement(child)


def inspect_ancestors(reader, focus):
    walker = reader.automation.RawViewWalker
    node = focus
    for _ in range(24):
        if not node or node.CurrentProcessId != focus.CurrentProcessId:
            break
        if node.CurrentControlType == 50030:
            value = get_pattern(reader, node, 'ValuePattern')
            raw = value.CurrentValue if value is not None else None
            print('Document identity:', ntp_kind(raw))
            print('Document category:', ntp_detail(raw))
            return
        node = walker.GetParentElement(node)
    print('Document identity: unavailable')


def inspect_text(reader, node, pattern):
    # Direct pattern inspection intentionally does not use SelectionReader.read:
    # that method rejects ComboBox before querying TextPattern.
    from system.ui_automation import Selection, normalize_line_endings
    ranges = pattern.GetSelection()
    count = int(ranges.Length) if ranges else 0
    print('  Selection count:', count)
    if count != 1:
        return
    selected = ranges.GetElement(0)
    if not selected:
        return
    exact = selected.GetText(len(FIXTURE) + 1) == FIXTURE
    readonly = selected.GetAttributeValue(reader.api.UIA_IsReadOnlyAttributeId)
    editable = readonly is False or (type(readonly) is int and readonly == 0)
    print('  Fixture selection matches:', exact)
    print('  Selection editable:', editable)
    if not exact or not editable:
        return
    selection = Selection(node, selected.Clone(), FIXTURE)
    before, after = reader.document_context(selection)
    print('  Exact surrounding context verified: True')
    value = get_pattern(reader, node, 'ValuePattern')
    if value is not None:
        print('  Value matches TextPattern document:',
              normalize_line_endings(value.CurrentValue) == before + FIXTURE + after)
    for i, char in enumerate(FIXTURE):
        reader.character_range(node, before + FIXTURE[:i], char, FIXTURE[i+1:] + after)
    print('  Exact character boundaries verified: True')


def inspect(reader, focus):
    inspect_ancestors(reader, focus)
    for index, (node, depth) in enumerate(children(reader, focus)):
        if node.CurrentControlType not in (50003, 50004) and depth != 0:
            continue
        if node.CurrentIsPassword or not node.CurrentIsEnabled:
            continue
        print('Candidate:', index, 'depth:', depth, 'type:', node.CurrentControlType)
        print('  Keyboard focus:', bool(node.CurrentHasKeyboardFocus))
        print('  AutomationId is input:', node.CurrentAutomationId == 'input')
        print('  AutomationId is realbox:', node.CurrentAutomationId == 'realbox')
        text = get_pattern(reader, node, 'TextPattern')
        text2 = get_pattern(reader, node, 'TextPattern2')
        value = get_pattern(reader, node, 'ValuePattern')
        print('  TextPattern:', text is not None, 'TextPattern2:', text2 is not None,
              'ValuePattern:', value is not None)
        if value is not None:
            print('  Value read-only:', bool(value.CurrentIsReadOnly))
        pattern = text if text is not None else text2
        if pattern is not None:
            try:
                inspect_text(reader, node, pattern)
            except Exception as error:
                print('  Context or range verification stopped:', type(error).__name__)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--version', action='version', version=PROBE_VERSION)
    parser.add_argument('--show-location', action='store_true',
                        help='Opt in to sanitized document locations on a disposable new tab only.')
    args = parser.parse_args()
    from system.foreground_route import focus_session, foreground_snapshot, window_family, window_executable, _reader
    print('Select exactly ghbdtn in the center search field on a new tab. Do not press Enter.')
    print('Inspection starts in 5 seconds. No input or clipboard operations.')
    time.sleep(5)
    try:
        with focus_session():
            snap = foreground_snapshot()
            if not snap or window_family(snap[0]) != 'chromium':
                print('No recognized Chromium foreground window.'); return
            reader = _reader()
            focus = reader.automation.GetFocusedElement()
            if not focus or not focus.CurrentHasKeyboardFocus or focus.CurrentIsPassword or not focus.CurrentIsEnabled:
                print('Focused element is not eligible.'); return
            print('Foreground executable:', window_executable(snap[0]))
            inspect(reader, focus)
            current = reader.automation.GetFocusedElement()
            stable = bool(foreground_snapshot() == snap and current and
                          reader.automation.CompareElements(current, focus))
            print('Focus remained stable:', stable)
            if args.show_location:
                if stable and fixture_verified(reader, focus) and foreground_snapshot() == snap:
                    inspect_document_locations(reader, focus)
                else:
                    print('Document location withheld: fixture or focus not verified.')
    except Exception as error:
        print('Probe stopped:', type(error).__name__)
    finally:
        print('No keyboard input, clipboard operations or navigation performed.')


if __name__ == '__main__':
    main()
