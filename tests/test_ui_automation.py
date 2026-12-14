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
