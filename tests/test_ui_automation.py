"""Exercise range boundaries with a simulated UIA text provider."""
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from system.ui_automation import SelectionReader, UnsafeSelection


class FakeTextRange:
    def __init__(self, text, start=0, end=None):
        self.text = text
        self.start = start
        self.end = len(text) if end is None else end

    def Clone(self):
        return FakeTextRange(self.text, self.start, self.end)

    def GetText(self, count):
        return self.text[self.start:self.end][:count]

    def MoveEndpointByRange(self, endpoint, other, other_endpoint):
        value = other.start if other_endpoint == 0 else other.end
        self._move_to(endpoint, value)

    def _move_to(self, endpoint, value):
        if endpoint == 0:
            self.start = value
            self.end = max(self.end, value)
        else:
            self.end = value
            self.start = min(self.start, value)

    def MoveEndpointByUnit(self, endpoint, unit, count):
        assert unit == 0
        old = self.start if endpoint == 0 else self.end
        value = min(len(self.text), max(0, old + count))
        self._move_to(endpoint, value)
        return value - old

    def GetAttributeValue(self, attribute):
        return False


@pytest.mark.parametrize('raw,before,character,after', [
    ('abc abc', 'abc a', 'b', 'c'),
    ('A\r\n\r\nB', 'A\n\n', 'B', ''),
    ('😊\r\nAB', '😊\nA', 'B', ''),
    ('xyz', '', 'x', 'yz'),
])
def test_exact_character_range(raw, before, character, after):
    reader = SelectionReader(Mock(), SimpleNamespace(UIA_IsReadOnlyAttributeId=1))
    reader.document_range = Mock(side_effect=lambda element: FakeTextRange(raw))
    selected = reader.character_range(object(), before, character, after)
    assert selected.text == character
    assert reader.document_context(selected) == (before, after)


def test_character_range_rejects_changed_document():
    reader = SelectionReader(Mock(), SimpleNamespace(UIA_IsReadOnlyAttributeId=1))
    reader.document_range = Mock(return_value=FakeTextRange('different'))
    with pytest.raises(UnsafeSelection):
        reader.character_range(object(), 'a', 'b', 'c')


def _editor(name, *, process=1, control_type=50004, focus=False, password=False):
    element = Mock()
    element.CurrentClassName = name
    element.CurrentControlType = control_type
    element.CurrentProcessId = process
    element.CurrentIsEnabled = True
    element.CurrentIsPassword = password
    element.CurrentHasKeyboardFocus = focus
    element.GetCurrentPattern.return_value = None
    return element


def _provide_selection(element, text='ghbdtn', *, enclosing=None, readonly=False, collapsed=False):
    text_range = Mock()
    text_range.CompareEndpoints.return_value = 0 if collapsed else -1
    text_range.GetText.return_value = text
    text_range.GetAttributeValue.return_value = readonly
    text_range.GetEnclosingElement.return_value = enclosing if enclosing is not None else element
    text_range.Clone.return_value = text_range
    ranges = Mock(Length=1)
    ranges.GetElement.return_value = text_range
    element.GetCurrentPattern.return_value = Mock()
    element.GetCurrentPattern.return_value.QueryInterface.return_value.GetSelection.return_value = ranges
    return text_range


def _selection_reader(focus, parents=()):
    automation = Mock()
    automation.GetFocusedElement.return_value = focus
    automation.CompareElements.side_effect = lambda a, b: a is b
    chain = dict(zip((focus, *parents), (*parents, None)))
    automation.RawViewWalker.GetParentElement.side_effect = lambda e: chain.get(e)
    api = SimpleNamespace(UIA_TextPatternId=1, IUIAutomationTextPattern=object(), UIA_IsReadOnlyAttributeId=2)
    return SelectionReader(automation, api)


def test_read_generic_focused_provider():
    focus = _editor('ProseMirror', focus=True, control_type=50030)
    _provide_selection(focus)
    reader = _selection_reader(focus)
    assert reader.read().element is focus
    assert reader.read().text == 'ghbdtn'


def test_read_nearest_edit_ancestor_of_native_context():
    focus = _editor('native-edit-context', focus=True)
    parent = _editor('editable ancestor')
    _provide_selection(parent)
    reader = _selection_reader(focus, (parent,))
    assert reader.read().element is parent
    assert reader.read().text == 'ghbdtn'


@pytest.mark.parametrize('control_type,process', [(50030, 1), (50004, 2)])
def test_no_document_ancestor_or_foreign_process(control_type, process):
    from system.ui_automation import SelectionUnavailable
    focus = _editor('native-edit-context', focus=True)
    parent = _editor('other', process=process, control_type=control_type)
    _provide_selection(parent)
    reader = _selection_reader(focus, (parent,))
    with pytest.raises(SelectionUnavailable):
        reader.read()
    parent.GetCurrentPattern.assert_not_called()


def test_ancestor_selection_of_unrelated_child_rejected():
    focus = _editor('native-edit-context', focus=True)
    parent = _editor('ancestor')
    other = _editor('another child')
    _provide_selection(parent, enclosing=other)
    with pytest.raises(UnsafeSelection):
        _selection_reader(focus, (parent,)).read()


def test_password_ancestor_rejected():
    focus = _editor('native-edit-context', focus=True)
    parent = _editor('protected', password=True)
    with pytest.raises(UnsafeSelection):
        _selection_reader(focus, (parent,)).read()
    parent.GetCurrentPattern.assert_not_called()


@pytest.mark.parametrize('readonly', [True, None, 'unknown'])
def test_readonly_or_unknown_editability_rejected_before_text_read(readonly):
    focus = _editor('other', focus=True)
    text_range = _provide_selection(focus, readonly=readonly)
    with pytest.raises(UnsafeSelection):
        _selection_reader(focus).read()
    text_range.GetText.assert_not_called()


def test_real_caret_does_not_search_ancestors():
    from system.ui_automation import NoSelection
    focus = _editor('other', focus=True)
    _provide_selection(focus, collapsed=True)
    reader = _selection_reader(focus)
    with pytest.raises(NoSelection):
        reader.read()
    reader.automation.RawViewWalker.GetParentElement.assert_not_called()


def test_revalidate_rejects_changed_context_even_when_range_compares_equal():
    focus = _editor('other', focus=True)
    text_range = _provide_selection(focus)
    text_range.Compare.return_value = True
    reader = _selection_reader(focus)
    selection = reader.read()
    reader.document_context = Mock(return_value=('different', 'suffix'))
    with pytest.raises(UnsafeSelection, match='context changed'):
        reader.revalidate(selection, expected_context=('prefix', 'suffix'))


def test_native_empty_range_can_resolve_nearest_edit_provider():
    focus = _editor('native-edit-context', focus=True)
    _provide_selection(focus, collapsed=True)
    parent = _editor('editor')
    _provide_selection(parent)
    reader = _selection_reader(focus, (parent,))
    assert reader.read().element is parent


def test_ancestor_provider_no_longer_valid_after_tree_change():
    focus = _editor('native-edit-context', focus=True)
    parent = _editor('editor')
    _provide_selection(parent)
    reader = _selection_reader(focus, (parent,))
    selection = reader.read()
    reader.automation.RawViewWalker.GetParentElement.side_effect = lambda _: None
    with pytest.raises(UnsafeSelection, match='ancestry changed'):
        reader.revalidate(selection)


def test_select_character_checks_full_expected_context():
    reader = SelectionReader(Mock(), Mock())
    selection = Mock()
    reader.revalidate = Mock(side_effect=UnsafeSelection('Selection context changed.'))
    with pytest.raises(UnsafeSelection):
        reader.select_character(selection, expected_context=('before', 'after'))
    selection.text_range.Select.assert_called_once()
    reader.revalidate.assert_called_once_with(selection, expected_context=('before', 'after'))


@pytest.mark.parametrize('before,text,after', [('A\n\n', 'ghbdtn', ' Z'), ('abc ', 'abc', ' abc'), ('', 'word', '')])
def test_verified_span_preserves_exact_context(before, text, after):
    reader = SelectionReader(Mock(), SimpleNamespace(UIA_IsReadOnlyAttributeId=1))
    raw = (before+text+after).replace('\n', '\r\n')
    reader.document_range = Mock(side_effect=lambda element: FakeTextRange(raw))
    span = reader.verified_span(object(), before, text, after)
    assert span.text == text
    assert reader.document_context(span) == (before, after)


def test_verified_span_rejects_control_character():
    reader = SelectionReader(Mock(), SimpleNamespace(UIA_IsReadOnlyAttributeId=1))
    reader.document_range = Mock()
    with pytest.raises(UnsafeSelection):
        reader.verified_span(object(), '', 'gh\nb', '')
    reader.document_range.assert_not_called()
