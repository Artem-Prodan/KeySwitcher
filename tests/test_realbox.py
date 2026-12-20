"""Realbox identity and selection safety; Windows delivery is tested manually."""
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from system.realbox import focused_identity, RealboxReader
from system.ui_automation import SelectionReader, UnsafeSelection
from tools.debug_realbox import ntp_detail
from test_ui_automation import _editor, _provide_selection, _selection_reader


@pytest.fixture
def setup_realbox():
    focus = _editor('', process=7, control_type=50003, focus=True)
    focus.CurrentAutomationId = 'input'
    focus.GetRuntimeId.return_value = (1, 2)
    doc = _editor('', process=7, control_type=50030)
    doc.GetRuntimeId.return_value = (3, 4)
    reader = _selection_reader(focus, (doc,))
    reader.api.UIA_ValuePatternId = 3
    reader.api.IUIAutomationValuePattern = object()
    _provide_selection(focus)
    text = focus.GetCurrentPattern.return_value
    value = Mock()
    value.QueryInterface.return_value = SimpleNamespace(CurrentIsReadOnly=False, CurrentValue='ghbdtn')
    page = Mock()
    page.QueryInterface.return_value = SimpleNamespace(CurrentValue='chrome://new-tab-page/')
    focus.GetCurrentPattern.side_effect = lambda id: value if id == 3 else text
    doc.GetCurrentPattern.return_value = page
    return reader, focus, doc, value, page


def test_exact_identity_and_selection(setup_realbox):
    reader, focus, _, _, _ = setup_realbox
    identity = focused_identity(reader, focus, 'chrome.exe')
    assert identity == (7, (1, 2), (3, 4))
    with pytest.raises(UnsafeSelection, match='not a text editor'):
        reader.read(focus)
    real = RealboxReader(reader, identity, lambda node: focused_identity(reader, node, 'chrome.exe'))
    assert real.read(focus).text == 'ghbdtn'
    focus.CurrentAutomationId = 'other'
    with pytest.raises(UnsafeSelection, match='identity changed'):
        real.read(focus)


@pytest.mark.parametrize('url', ['https://example.com/', 'chrome://settings/', 'chrome://newtab/extra', 'edge://newtab/', 'https://ntp.msn.com/edge/ntp'])
def test_other_page_rejected(setup_realbox, url):
    reader, focus, _, _, page = setup_realbox
    page.QueryInterface.return_value.CurrentValue = url
    assert focused_identity(reader, focus, 'chrome.exe') is None


@pytest.mark.parametrize('exe', ['msedge.exe','ccleanerbrowser.exe','other.exe'])
def test_unverified_browser_rejected(setup_realbox, exe):
    reader, focus, *_ = setup_realbox
    assert focused_identity(reader, focus, exe) is None


@pytest.mark.parametrize('key,value', [('CurrentIsPassword',True), ('CurrentIsEnabled',False), ('CurrentHasKeyboardFocus',False), ('CurrentAutomationId','other'), ('CurrentControlType',50004)])
def test_ineligible_field(setup_realbox, key, value):
    reader, focus, *_ = setup_realbox
    setattr(focus,key,value)
    assert focused_identity(reader, focus, 'chrome.exe') is None


def test_readonly_and_cross_process_rejected(setup_realbox):
    reader, focus, doc, value, _ = setup_realbox
    value.QueryInterface.return_value.CurrentIsReadOnly = True
    assert focused_identity(reader, focus, 'chrome.exe') is None
    value.QueryInterface.return_value.CurrentIsReadOnly = False
    doc.CurrentProcessId = 8
    assert focused_identity(reader, focus, 'chrome.exe') is None


def test_text_must_match_value(setup_realbox, monkeypatch):
    reader, focus, _, value, _ = setup_realbox
    identity = focused_identity(reader, focus, 'chrome.exe')
    real = RealboxReader(reader, identity, lambda node: identity)
    monkeypatch.setattr(SelectionReader, 'document_text', lambda self, element: 'ghbdtn')
    assert real.document_text(focus) == 'ghbdtn'
    value.QueryInterface.return_value.CurrentValue = 'different'
    with pytest.raises(UnsafeSelection, match='value and text range differ'):
        real.document_text(focus)


@pytest.mark.parametrize('url,category', [
    ('https://ntp.msn.com/edge/ntp?private=SECRET', 'msn-ntp:edge-ntp'),
    ('https://example.com/private?secret=SECRET', 'web-document'),
    ('ccleaner://newtab/?secret=SECRET', 'internal:ccleaner:newtab:root'),
    ('chrome-search://local-ntp/local-ntp.html', 'internal:chrome-search:local-ntp:local-ntp-html'),
    ('chrome://SECRET/private', 'internal:chrome:other:other'),
])
def test_diagnostic_never_echoes_arbitrary_url(url, category):
    assert ntp_detail(url) == category


@pytest.mark.parametrize('url', [
    'https://ntp.msn.com/edge/ntp',
    'https://ntp.msn.cn/edge/ntp?private=SECRET',
])
def test_edge_exact_document_and_edit_provider(setup_realbox, url):
    reader, focus, _, _, page = setup_realbox
    focus.CurrentControlType = 50004
    focus.CurrentAutomationId = 'other'
    page.QueryInterface.return_value.CurrentValue = url
    identity = focused_identity(reader, focus, 'msedge.exe')
    assert identity == (7, (1, 2), (3, 4))
    real = RealboxReader(reader, identity, lambda node: focused_identity(reader, node, 'msedge.exe'))
    assert real.read(focus).text == 'ghbdtn'
    page.QueryInterface.return_value.CurrentValue = 'https://example.com/'
    with pytest.raises(UnsafeSelection, match='identity changed'):
        real.read(focus)


@pytest.mark.parametrize('url', [
    'http://ntp.msn.com/edge/ntp', 'https://ntp.msn.com/edge/ntp/extra',
    'https://ntp.msn.com:444/edge/ntp', 'https://ntp.msn.com.evil.example/edge/ntp',
    'https://evil.example/edge/ntp', 'https://user@ntp.msn.com/edge/ntp',
    'https://ntp.msn.com/other', 'chrome://newtab/', 'edge://newtab/',
    'https://ntp.msn.com/edge/ntp\n',
])
def test_edge_rejects_other_documents(setup_realbox, url):
    reader, focus, _, _, page = setup_realbox
    focus.CurrentControlType = 50004
    page.QueryInterface.return_value.CurrentValue = url
    assert focused_identity(reader, focus, 'msedge.exe') is None


def test_edge_rejects_nested_document(setup_realbox):
    reader, focus, doc, _, page = setup_realbox
    focus.CurrentControlType = 50004
    page.QueryInterface.return_value.CurrentValue = 'https://ntp.msn.com/edge/ntp'
    outer = _editor('', process=7, control_type=50030)
    reader.automation.RawViewWalker.GetParentElement.side_effect = lambda node: {focus: doc, doc: outer}.get(node)
    assert focused_identity(reader, focus, 'msedge.exe') is None


def test_edge_and_ccleaner_reject_wrong_control_or_document(setup_realbox):
    reader, focus, _, _, page = setup_realbox
    page.QueryInterface.return_value.CurrentValue = 'https://ntp.msn.com/edge/ntp'
    assert focused_identity(reader, focus, 'msedge.exe') is None
    focus.CurrentControlType = 50004
    assert focused_identity(reader, focus, 'ccleanerbrowser.exe') is None


@pytest.mark.parametrize('executable,control_type,url,allowed', [
    ('chrome.exe', 50003, 'chrome://new-tab-page/', True),
    ('msedge.exe', 50004, 'https://ntp.msn.com/edge/ntp?fixture=1', True),
    ('msedge.exe', 50004, 'https://example.com/', False),
    ('ccleanerbrowser.exe', 50003, 'chrome://new-tab-page/', False),
    ('ccleanerbrowser.exe', 50003, 'chrome-extension://jfijboeaeajnoejbcdbhejlnmhepeige/index.html', True),
    ('ccleanerbrowser.exe', 50004, 'chrome-extension://jfijboeaeajnoejbcdbhejlnmhepeige/index.html', False),
    ('chrome.exe', 50003, 'chrome-extension://jfijboeaeajnoejbcdbhejlnmhepeige/index.html', False),
])
def test_foreground_realbox_dispatch(setup_realbox, monkeypatch, executable, control_type, url, allowed):
    from system import foreground_route as routes
    reader, focus, _, _, page = setup_realbox
    focus.CurrentControlType = control_type
    page.QueryInterface.return_value.CurrentValue = url
    monkeypatch.setattr(routes, 'foreground_snapshot', lambda: (10, 7, 11, ('activity', 1)))
    monkeypatch.setattr(routes, 'window_executable', lambda window: executable)
    monkeypatch.setattr(routes, '_reader', lambda: reader)
    assert bool(routes.browser_realbox_identity(10)) is allowed
    assert routes.browser_realbox_identity(99) is None


def test_foreground_realbox_rejects_focus_change(setup_realbox, monkeypatch):
    from system import foreground_route as routes
    reader, focus, _, _, page = setup_realbox
    focus.CurrentControlType = 50004
    page.QueryInterface.return_value.CurrentValue = 'https://ntp.msn.com/edge/ntp'
    snapshots = iter([(10, 7, 11, ('activity', 1)), (10, 7, 11, ('activity', 2))])
    monkeypatch.setattr(routes, 'foreground_snapshot', lambda: next(snapshots))
    monkeypatch.setattr(routes, 'window_executable', lambda window: 'msedge.exe')
    monkeypatch.setattr(routes, '_reader', lambda: reader)
    assert routes.browser_realbox_identity(10) is None


CCLEANER_PAGE = 'chrome-extension://jfijboeaeajnoejbcdbhejlnmhepeige/index.html'


@pytest.mark.parametrize('suffix', ['', '?fixture=1', '#fixture', '?fixture=1#fixture'])
def test_ccleaner_exact_document_and_selection(setup_realbox, suffix):
    reader, focus, _, _, page = setup_realbox
    focus.CurrentAutomationId = 'other'
    page.QueryInterface.return_value.CurrentValue = CCLEANER_PAGE + suffix
    identity = focused_identity(reader, focus, 'ccleanerbrowser.exe')
    assert identity == (7, (1, 2), (3, 4))
    real = RealboxReader(reader, identity, lambda node: focused_identity(reader, node, 'ccleanerbrowser.exe'))
    assert real.read(focus).text == 'ghbdtn'
    page.QueryInterface.return_value.CurrentValue = CCLEANER_PAGE + '/other'
    with pytest.raises(UnsafeSelection, match='identity changed'):
        real.read(focus)


@pytest.mark.parametrize('url', [
    'chrome-extension://aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa/index.html',
    'chrome-extension://jfijboeaeajnoejbcdbhejlnmhepeige/other.html',
    'chrome-extension://jfijboeaeajnoejbcdbhejlnmhepeige/index.html/extra',
    'chrome-extension://jfijboeaeajnoejbcdbhejlnmhepeige:123/index.html',
    'chrome-extension://user@jfijboeaeajnoejbcdbhejlnmhepeige/index.html',
    'chrome-extension://jfijboeaeajnoejbcdbhejlnmhepeige.evil/index.html',
    'https://jfijboeaeajnoejbcdbhejlnmhepeige/index.html',
    'https://example.com/?target=' + CCLEANER_PAGE,
    'chrome://newtab/', CCLEANER_PAGE + '\n',
    'chrome-extension://jfijboeaeajnoejbcdbhejlnmhepeige/%69ndex.html',
])
def test_ccleaner_rejects_unverified_documents(setup_realbox, url):
    reader, focus, _, _, page = setup_realbox
    page.QueryInterface.return_value.CurrentValue = url
    assert focused_identity(reader, focus, 'ccleanerbrowser.exe') is None


def test_ccleaner_rejects_nested_document(setup_realbox):
    reader, focus, doc, _, page = setup_realbox
    page.QueryInterface.return_value.CurrentValue = CCLEANER_PAGE
    outer = _editor('', process=7, control_type=50030)
    reader.automation.RawViewWalker.GetParentElement.side_effect = lambda node: {focus: doc, doc: outer}.get(node)
    assert focused_identity(reader, focus, 'ccleanerbrowser.exe') is None


@pytest.mark.parametrize('key,value', [('CurrentIsPassword', True), ('CurrentIsEnabled', False),
                                       ('CurrentHasKeyboardFocus', False), ('CurrentControlType', 50004)])
def test_ccleaner_rejects_ineligible_field(setup_realbox, key, value):
    reader, focus, _, _, page = setup_realbox
    page.QueryInterface.return_value.CurrentValue = CCLEANER_PAGE
    setattr(focus, key, value)
    assert focused_identity(reader, focus, 'ccleanerbrowser.exe') is None


def test_ccleaner_rejects_readonly_or_cross_process(setup_realbox):
    reader, focus, doc, value, page = setup_realbox
    page.QueryInterface.return_value.CurrentValue = CCLEANER_PAGE
    value.QueryInterface.return_value.CurrentIsReadOnly = True
    assert focused_identity(reader, focus, 'ccleanerbrowser.exe') is None
    value.QueryInterface.return_value.CurrentIsReadOnly = False
    doc.CurrentProcessId = 8
    assert focused_identity(reader, focus, 'ccleanerbrowser.exe') is None
