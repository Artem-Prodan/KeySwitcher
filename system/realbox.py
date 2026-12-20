"""Narrow browser new-tab search identity and read-only provider checks."""
from urllib.parse import urlsplit
from system.ui_automation import SelectionReader, UnsafeSelection, normalize_line_endings

CHROME_NTP = frozenset(('chrome://newtab', 'chrome://newtab/',
                        'chrome://new-tab-page', 'chrome://new-tab-page/'))

CCLEANER_NTP_HOST = 'jfijboeaeajnoejbcdbhejlnmhepeige'
SUPPORTED_BROWSERS = frozenset(('chrome.exe', 'msedge.exe', 'ccleanerbrowser.exe'))


def edge_ntp_url(value):
    """The observed Edge MSN new-tab endpoint, not arbitrary MSN pages."""
    if not isinstance(value, str) or not value or any(c.isspace() for c in value) or '\\' in value:
        return False
    try:
        parsed = urlsplit(value)
        return (parsed.scheme == 'https' and parsed.hostname in ('ntp.msn.com', 'ntp.msn.cn')
                and parsed.username is None and parsed.password is None
                and parsed.port in (None, 443) and parsed.path == '/edge/ntp')
    except ValueError:
        return False


def ccleaner_ntp_url(value):
    """Match only the observed CCleaner new-tab extension document."""
    if not isinstance(value, str) or not value or any(c.isspace() for c in value) or '\\' in value:
        return False
    try:
        parsed = urlsplit(value)
        return (parsed.scheme == 'chrome-extension' and parsed.netloc == CCLEANER_NTP_HOST
                and parsed.path == '/index.html')
    except ValueError:
        return False


def _document_matches(executable, value):
    if executable == 'chrome.exe':
        return isinstance(value, str) and value in CHROME_NTP
    if executable == 'msedge.exe':
        return edge_ntp_url(value)
    if executable == 'ccleanerbrowser.exe':
        return ccleaner_ntp_url(value)
    return False


def _document_is_top_level(walker, document):
    # Reject nested document providers; do not treat an embedded copy of the
    # page as the active new-tab search editor.
    node = walker.GetParentElement(document)
    for _ in range(24):
        if not node:
            return True
        if node.CurrentControlType == 50030:
            return False
        if node.CurrentControlType == 50032:  # Top-level UIA Window boundary.
            return True
        node = walker.GetParentElement(node)
    return False


def value_pattern(reader, node):
    pattern = node.GetCurrentPattern(reader.api.UIA_ValuePatternId)
    if not pattern:
        raise UnsafeSelection('Realbox ValuePattern unavailable.')
    return pattern.QueryInterface(reader.api.IUIAutomationValuePattern)


def focused_identity(reader, focus, executable):
    """Only a focused, editable, narrowly identified new-tab search control."""
    if (executable not in SUPPORTED_BROWSERS or not focus or not focus.CurrentHasKeyboardFocus
            or focus.CurrentIsPassword or not focus.CurrentIsEnabled):
        return None
    if executable == 'chrome.exe':
        if focus.CurrentControlType != 50003 or focus.CurrentAutomationId != 'input':
            return None
    elif executable == 'ccleanerbrowser.exe':
        if focus.CurrentControlType != 50003:
            return None
    elif focus.CurrentControlType != 50004:
        return None
    pid = focus.CurrentProcessId
    walker = reader.automation.RawViewWalker
    node = focus
    for _ in range(24):
        if not node or node.CurrentProcessId != pid:
            return None
        if node.CurrentControlType == 50030:
            if not _document_matches(executable, value_pattern(reader, node).CurrentValue):
                return None
            if executable in ('msedge.exe', 'ccleanerbrowser.exe') and not _document_is_top_level(walker, node):
                return None
            field_id, doc_id = tuple(focus.GetRuntimeId()), tuple(node.GetRuntimeId())
            if not (0 < len(field_id) <= 64 and 0 < len(doc_id) <= 64):
                return None
            if value_pattern(reader, focus).CurrentIsReadOnly:
                return None
            return (pid, field_id, doc_id)
        node = walker.GetParentElement(node)
    return None


class RealboxReader(SelectionReader):
    """ComboBox support is scoped to the verified Realbox instance, never global."""
    def __init__(self, base, expected_identity, identity_check):
        super().__init__(base.automation, base.api)
        self.expected_identity = expected_identity
        self.identity_check = identity_check

    def validate_provider(self, focus, provider):
        super().validate_provider(focus, provider)
        if (not self.automation.CompareElements(focus, provider)
                or self.identity_check(focus) != self.expected_identity):
            raise UnsafeSelection('Realbox identity changed.')

    def _allowed_control(self, element, focus):
        return element.CurrentControlType in (50003, 50004) and self.automation.CompareElements(element, focus)

    def document_text(self, element):
        result = super().document_text(element)
        value = value_pattern(self, element)
        if value.CurrentIsReadOnly or normalize_line_endings(value.CurrentValue) != result:
            raise UnsafeSelection('Realbox value and text range differ.')
        return result

    def document_context(self, selection):
        before, after = super().document_context(selection)
        if self.document_text(selection.element) != before + normalize_line_endings(selection.text) + after:
            raise UnsafeSelection('Realbox selection context changed.')
        return before, after
