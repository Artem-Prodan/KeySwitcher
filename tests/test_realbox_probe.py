from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from tools.debug_realbox import children, get_pattern, ntp_kind, MAX_NODES


@pytest.mark.parametrize('url,expected', [
    ('chrome://newtab/', 'known-new-tab'),
    ('chrome://new-tab-page/', 'known-new-tab'),
    ('edge://newtab/', 'known-new-tab'),
    ('chrome://settings/', 'other'),
    ('https://example.com/', 'other'),
    ('chrome://newtab/extra', 'other'),
    ('', 'unavailable'),
    (None, 'unavailable'),
])
def test_page_classification(url, expected):
    assert ntp_kind(url) == expected


def test_pattern_missing_or_error():
    reader = SimpleNamespace(api=SimpleNamespace(UIA_TextPatternId=10014))
    node = Mock()
    node.GetCurrentPattern.return_value = None
    assert get_pattern(reader, node, 'TextPattern') is None
    node.GetCurrentPattern.side_effect = RuntimeError
    assert get_pattern(reader, node, 'TextPattern') is None


def test_children_are_bounded_and_same_process():
    nodes = [SimpleNamespace(CurrentProcessId=7, CurrentControlType=50004, index=i)
             for i in range(MAX_NODES + 5)]
    focus = nodes[0]
    nodes[1].CurrentProcessId = 8
    walker = Mock()
    walker.GetFirstChildElement.side_effect = lambda n: nodes[1] if n is focus else None
    walker.GetNextSiblingElement.side_effect = lambda n: nodes[n.index+1] if n.index+1 < len(nodes) else None
    reader = SimpleNamespace(automation=SimpleNamespace(RawViewWalker=walker))
    result = list(children(reader, focus))
    assert len(result) <= MAX_NODES
    assert all(n.CurrentProcessId == 7 for n, _ in result)
    assert result[0] == (focus, 0)


@pytest.mark.parametrize('raw,expected', [
    ('chrome-extension://abcdefghijklmnopabcdefghijklmnop/newtab.html?secret=PRIVATE#SECRET',
     'chrome-extension://abcdefghijklmnopabcdefghijklmnop/newtab.html'),
    ('ccleaner-custom://newtab/index.html?query=SECRET', 'ccleaner-custom://newtab/index.html'),
    ('about:blank', 'about:blank'),
    ('file:///C:/Users/PRIVATE/test.html', 'redacted-or-not-a-hierarchical-url'),
    ('https://user:secret@example.com/path', 'redacted-or-not-a-hierarchical-url'),
    ('private title', 'redacted-or-not-a-hierarchical-url'),
    ('https://example.com/%73ecret', 'redacted-or-not-a-hierarchical-url'),
    ('https://example.com:invalid/path', 'redacted-or-not-a-hierarchical-url'),
    (None, 'unavailable'),
])
def test_opt_in_location_strips_sensitive_components(raw, expected):
    from tools.debug_realbox import sanitized_location
    assert sanitized_location(raw) == expected
