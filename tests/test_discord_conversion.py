"""Simulate a plain-text editor; real Discord and Windows delivery need manual tests."""
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from core.converter import convert_text
from services import discord_conversion as dc
from system.ui_automation import NoSelection, UnsafeSelection
from system.unicode_input import InputVerificationError, OWN_INPUT_MARKER


class Editor:
    def __init__(self, text, before='X ', after=' Y'):
        self.element = object()
        self.text = before + text + after
        self.before, self.after = before, after
        self.a, self.b = len(before), len(before) + len(text)
        self.writes = []
        self.nav = []
        self.epoch = 1
        self.focus = True
        self.delay = []
        self.fail_navigation = False
        self.fail_input = False

    def snapshot(self):
        return (10, 20, 30, ('activity', self.epoch)) if self.focus else None

    def read(self, element):
        assert element is self.element
        if self.a == self.b:
            raise NoSelection()
        return SimpleNamespace(element=element, text=self.text[self.a:self.b])

    def document_context(self, selection):
        return self.text[:self.a], self.text[self.b:]

    def document_text(self, element):
        return self.text

    def caret_prefix(self, element):
        return self.text[:self.a] if self.a == self.b else None

    def send(self, events, **kwargs):
        assert all(e.ki.dwExtraInfo == OWN_INPUT_MARKER for e in events)
        keys = [e.ki.wVk for e in events if not e.ki.dwFlags & 2]
        if any(keys):
            self.nav.append(keys)
            assert set(keys) <= {16, 37, 39}
            if self.fail_navigation:
                return len(events)
            if keys[0] == 37:
                self.b = self.a
            elif keys[0] == 16:
                self.b += keys.count(39)
            else:
                self.a = self.b = self.b + keys.count(39)
        else:
            text = ''.join(chr(e.ki.wScan) for e in events if not e.ki.dwFlags & 2)
            assert not any(c in dc.PRESERVED or c == '\r' for c in text)
            self.writes.append(text)
            if self.fail_input:
                text = '!'  # A non-acknowledged, possibly partial write.
            self.text = self.text[:self.a] + text + self.text[self.b:]
            self.a = self.b = self.a + len(text)
        return len(events)


def run(monkeypatch, editor, original, source, target, mode, delay=150):
    monkeypatch.setattr(dc, 'foreground_snapshot', editor.snapshot)
    monkeypatch.setattr(dc, 'send_unicode_inputs', editor.send)
    monkeypatch.setattr(dc, 'ACK_TIMEOUT', 0)
    monkeypatch.setattr(dc.time, 'sleep', editor.delay.append)
    timing = SimpleNamespace(submitted=0, completed=0)
    result = dc.convert_discord(editor, editor.read(editor.element), lambda: None, 10,
                                editor.before, editor.after, original,
                                convert_text(original, source, target), delay, mode, timing)
    return result, timing


@pytest.mark.parametrize('mode', ['animated','instant'])
@pytest.mark.parametrize('source,target,original', [
    ('en','ru','ghbdtn'), ('ru','en','привет'),
    ('en','ru','ghbdtn vbh ghbdtn'), ('ru','en','привет мир привет'),
    ('en','ru','ghbdtn\n\nvbh\nghjdthrf'), ('ru','en','привет\n\nмир\nпроверка'),
])
def test_both_modes_partial_selection_and_multiline(monkeypatch, mode, source,target,original):
    editor = Editor(original)
    expected = convert_text(original,source,target)
    result,timing = run(monkeypatch, editor, original, source,target,mode)
    assert result[0] == 'input_verified'
    assert editor.text == editor.before + expected + editor.after
    assert timing.submitted == timing.completed == len(editor.writes)
    if mode == 'animated':
        assert len(editor.writes) == sum(a!=b for a,b in zip(original,expected))
        assert editor.delay == [0.15]*len(editor.writes)
    else:
        assert not editor.delay
        assert len(editor.writes) == (3 if '\n' in original else 1)


def test_instant_whole_selection_uses_no_navigation(monkeypatch):
    editor = Editor('ghbdtn vbh')
    run(monkeypatch, editor, 'ghbdtn vbh','en','ru','instant')
    assert editor.writes == ['привет мир'] and editor.nav == []


def test_unsupported_selection_is_never_written(monkeypatch):
    editor = Editor('ghbdtn 😀')
    with pytest.raises(UnsafeSelection):
        run(monkeypatch, editor, 'ghbdtn 😀','en','ru','instant')
    assert not editor.nav and not editor.writes


def test_unacknowledged_navigation_does_not_type(monkeypatch):
    editor = Editor('ghbdtn'); editor.fail_navigation = True
    with pytest.raises(UnsafeSelection):
        run(monkeypatch, editor, 'ghbdtn','en','ru','animated')
    assert editor.nav == [[37]] and not editor.writes


def test_failed_batch_never_retries(monkeypatch):
    editor = Editor('ghbdtn'); editor.fail_input = True
    with pytest.raises(InputVerificationError):
        run(monkeypatch, editor, 'ghbdtn','en','ru','instant')
    assert editor.writes == ['привет']


def test_input_interruption_before_first_edit(monkeypatch):
    editor = Editor('ghbdtn')
    send = editor.send
    def interrupt(events, **kwargs):
        result = send(events, **kwargs)
        editor.epoch += 1
        return result
    editor.send = interrupt
    with pytest.raises(UnsafeSelection):
        run(monkeypatch, editor, 'ghbdtn','en','ru','animated')
    assert not editor.writes


def test_monitor_unavailable_no_input(monkeypatch):
    editor = Editor('ghbdtn')
    editor.snapshot = lambda: (10,20,30,('timestamp',42))
    result,_ = run(monkeypatch, editor, 'ghbdtn','en','ru','instant')
    assert result[0] == 'direct_unavailable'
    assert not editor.writes and not editor.nav


def test_wrong_selection_of_repeated_text_never_written(monkeypatch):
    editor = Editor('ghbdtn', before='ghbdtn ')
    send = editor.send
    def wrong_selection(events, **kwargs):
        result = send(events, **kwargs)
        if any(e.ki.wVk == 16 for e in events):
            # Same character at a different position in the document.
            editor.a, editor.b = 0, 1
        return result
    editor.send = wrong_selection
    with pytest.raises(UnsafeSelection):
        run(monkeypatch, editor, 'ghbdtn','en','ru','animated')
    assert not editor.writes


def test_interruption_after_first_write_never_submits_second(monkeypatch):
    editor = Editor('ghbdtn')
    send = editor.send
    def interrupt(events, **kwargs):
        result = send(events, **kwargs)
        if editor.writes:
            editor.epoch += 1
        return result
    editor.send = interrupt
    with pytest.raises(InputVerificationError):
        run(monkeypatch, editor, 'ghbdtn','en','ru','animated')
    assert editor.writes == ['п']


def test_delayed_selection_read_without_repeating_navigation(monkeypatch):
    editor = Editor('ghbdtn')
    send = editor.send
    read = editor.read
    pending = False
    def defer(events, **kwargs):
        nonlocal pending
        result = send(events, **kwargs)
        if any(e.ki.wVk == 16 for e in events):
            pending = True
        return result
    def stale_once(element):
        nonlocal pending
        if pending:
            pending = False
            raise NoSelection()
        return read(element)
    editor.send = defer
    editor.read = stale_once
    monkeypatch.setattr(dc, 'foreground_snapshot', editor.snapshot)
    monkeypatch.setattr(dc, 'send_unicode_inputs', editor.send)
    monkeypatch.setattr(dc.time, 'sleep', lambda delay: None)
    result = dc.convert_discord(editor, editor.read(editor.element), lambda: None, 10,
                                editor.before, editor.after, 'ghbdtn', 'привет', 0,
                                'animated', SimpleNamespace(submitted=0, completed=0))
    assert result[0] == 'input_verified'
    assert editor.nav.count([16,39]) == 6
    assert len(editor.writes) == 6


@pytest.mark.parametrize('separator', ['\n', '\v', '\u0085', '\u2028', '\u2029', '\u00a0'])
@pytest.mark.parametrize('mode', ['animated', 'instant'])
@pytest.mark.parametrize('source,target,first,last', [
    ('en', 'ru', 'ghbdtn', 'vbh'), ('ru', 'en', 'привет', 'мир'),
])
def test_structural_separators_are_preserved(monkeypatch, separator, mode, source, target, first, last):
    original = first + separator * 2 + last
    editor = Editor(original)
    result, timing = run(monkeypatch, editor, original, source, target, mode)
    expected = convert_text(original, source, target)
    assert result[0] == 'input_verified'
    assert editor.text == editor.before + expected + editor.after
    assert timing.submitted == timing.completed == (2 if mode == 'instant' else len(first + last))
    assert not any(separator in write for write in editor.writes)


@pytest.mark.parametrize('mode', ['animated', 'instant'])
@pytest.mark.parametrize('marker,category', [
    ('\u200b', 'zero-width-space'), ('\ufeff', 'bom-or-sentinel'),
    ('\ufffc', 'object-replacement'), ('\t', 'tab'), ('😀', 'none'),
])
def test_unknown_marker_rejected_without_logging_text(monkeypatch, caplog, mode, marker, category):
    original = 'ghbdtn' + marker + 'vbh'
    editor = Editor(original)
    with pytest.raises(UnsafeSelection):
        run(monkeypatch, editor, original, 'en', 'ru', mode)
    assert not editor.writes and not editor.nav
    assert 'reason=unsupported-character' in caplog.text
    assert 'structural=' + category in caplog.text
    assert 'unsupported=1' in caplog.text
    assert 'ghbdtn' not in caplog.text and 'vbh' not in caplog.text
    if marker != '\t':
        assert marker not in caplog.text


@pytest.mark.parametrize('mode', ['animated', 'instant'])
def test_changed_structural_boundary_is_rejected(mode):
    with pytest.raises(UnsafeSelection):
        dc._plan('g\u2028h', 'п\u2029р', mode)


@pytest.mark.parametrize('mode', ['animated', 'instant'])
def test_navigation_over_unexpected_line_unit_stops_before_next_write(monkeypatch, mode):
    original = 'g\u2029h'
    editor = Editor(original)
    send = editor.send
    def skip_incorrectly(events, **kwargs):
        # Emulate an editor whose navigation skips the paragraph separator
        # and lands one position too far. Full context must reject it.
        keys = [e.ki.wVk for e in events if not e.ki.dwFlags & 2]
        result = send(events, **kwargs)
        if keys == [39]:
            editor.a = editor.b = editor.b + 1
        return result
    editor.send = skip_incorrectly
    with pytest.raises(InputVerificationError):
        run(monkeypatch, editor, original, 'en', 'ru', mode)
    assert editor.writes == ['п']
    assert editor.text == editor.before + 'п\u2029h' + editor.after


@pytest.mark.parametrize('mode', ['animated', 'instant'])
@pytest.mark.parametrize('source,target,first,last', [
    ('en', 'ru', 'ghbdtn', 'vbh'), ('ru', 'en', 'привет', 'мир'),
])
@pytest.mark.parametrize('skip_marker', [False, True])
def test_line_sentinel_preserved_with_verified_navigation(monkeypatch, mode, source, target,
                                                         first, last, skip_marker):
    original = first + '\n\ufeff\n' + last
    editor = Editor(original)
    send = editor.send

    def navigate(events, **kwargs):
        keys = [e.ki.wVk for e in events if not e.ki.dwFlags & 2]
        result = send(events, **kwargs)
        # A virtual Slate marker can be skipped by native caret navigation.
        if skip_marker and keys == [39] and editor.text[editor.b:editor.b+1] == dc.SENTINEL:
            editor.a = editor.b = editor.b + 1
        return result

    editor.send = navigate
    result, timing = run(monkeypatch, editor, original, source, target, mode)
    assert result[0] == 'input_verified'
    assert editor.text == editor.before + convert_text(original, source, target) + editor.after
    assert timing.submitted == timing.completed == (2 if mode == 'instant' else len(first + last))
    assert all(dc.SENTINEL not in write and '\n' not in write for write in editor.writes)
    assert editor.nav.count([39]) == (2 if skip_marker else 3)


@pytest.mark.parametrize('mode', ['animated', 'instant'])
@pytest.mark.parametrize('failure', ['overshoot', 'no-progress', 'document-change'])
def test_sentinel_navigation_fails_closed(monkeypatch, mode, failure):
    original = 'g\n\ufeff\nh'
    editor = Editor(original)
    send = editor.send

    def navigate(events, **kwargs):
        keys = [e.ki.wVk for e in events if not e.ki.dwFlags & 2]
        if keys != [39]:
            return send(events, **kwargs)
        if failure == 'no-progress':
            return len(events)
        result = send(events, **kwargs)
        if failure == 'overshoot':
            editor.a = editor.b = editor.b + 3
        else:
            editor.text += '!'
        return result

    editor.send = navigate
    with pytest.raises(InputVerificationError):
        run(monkeypatch, editor, original, 'en', 'ru', mode)
    assert editor.writes == ['п']
    assert '\ufeff' in editor.text


@pytest.mark.parametrize('mode', ['animated', 'instant'])
def test_marker_inside_word_stays_unsupported_even_in_multiline(monkeypatch, caplog, mode):
    original = 'g\ufeffh\nvbh'
    editor = Editor(original)
    with pytest.raises(UnsafeSelection):
        run(monkeypatch, editor, original, 'en', 'ru', mode)
    assert not editor.writes and not editor.nav
    assert 'sentinel-position=interior' in caplog.text
    assert original not in caplog.text


@pytest.mark.parametrize('mode', ['animated', 'instant'])
def test_changed_sentinel_cannot_be_submitted(mode):
    with pytest.raises(UnsafeSelection):
        dc._plan('g\n\ufeffh', 'п\n р', mode)
