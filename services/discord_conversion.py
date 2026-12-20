"""Experimental plain-text Discord route: native navigation, read-only UIA proof.
Never use UIA Range.Select, paste, Enter, or automatic re-submission.
"""
import logging
import time

from core.layouts import EN_LAYOUT, RU_LAYOUT
from system.foreground_route import foreground_snapshot
from system.ui_automation import NoSelection, SelectionUnavailable, UnsafeSelection
from system.unicode_input import (
    InputVerificationError, build_navigation_inputs, build_unicode_inputs,
    normalize_line_endings, send_unicode_inputs, tag_own_inputs,
)

MAX_SELECTION = 256
ACK_TIMEOUT = 0.75
ACK_POLL = 0.02
PLAIN = frozenset(EN_LAYOUT + RU_LAYOUT + ' ')
# UIA can expose line/paragraph boundaries or non-breaking spaces as text.
# Keep their exact representation; never submit them as Unicode input.
LINE_BOUNDARIES = frozenset(('\n', '\v', '\u0085', '\u2028', '\u2029'))
SENTINEL = '\ufeff'
PRESERVED = LINE_BOUNDARIES | frozenset(('\u00a0', SENTINEL))
LEFT, RIGHT = 0x25, 0x27


def _at_line_boundary(text, i):
    return ((i > 0 and text[i - 1] in LINE_BOUNDARIES)
            or (i + 1 < len(text) and text[i + 1] in LINE_BOUNDARIES))


def _unsupported_count(text):
    # Slate may expose U+FEFF at a line boundary. Never treat an arbitrary
    # in-word marker as editable plain text, or send a marker to the editor.
    return sum(
        (c not in PLAIN and c not in PRESERVED)
        or (c == SENTINEL and not _at_line_boundary(text, i))
        for i, c in enumerate(text)
    )


def _log_selection_rejection(original, converted, reason, label="Discord"):
    # Only fixed structural categories and a count; never report arbitrary
    # character values, selected text, or surrounding document contents.
    known = (('lf', '\n'), ('vertical-tab', '\v'), ('nel', '\u0085'),
             ('line-separator', '\u2028'), ('paragraph-separator', '\u2029'),
             ('nbsp', '\u00a0'), ('zero-width-space', '\u200b'),
             ('bom-or-sentinel', '\ufeff'), ('object-replacement', '\ufffc'),
             ('tab', '\t'))
    flags = ','.join(name for name, char in known if char in original or char in converted) or 'none'
    positions = {
        'line-boundary' if _at_line_boundary(original, i) else
        'selection-edge' if i in (0, len(original) - 1) else 'interior'
        for i, c in enumerate(original) if c == SENTINEL
    }
    logging.getLogger('keyswitcher').warning(
        '%s selection diagnostic: reason=%s structural=%s unsupported=%d sentinel-position=%s.',
        label, reason, flags, _unsupported_count(original), ','.join(sorted(positions)) or 'none')


def _plan(original, converted, mode, label="Discord"):
    if (mode not in ('animated', 'instant') or not original or len(original) > MAX_SELECTION
            or len(original) != len(converted)):
        _log_selection_rejection(original, converted, 'mode-or-length', label)
        raise UnsafeSelection(f'{label} experimental route requires plain EN/RU text of at most 256 characters.')
    if _unsupported_count(original) or _unsupported_count(converted):
        _log_selection_rejection(original, converted, 'unsupported-character', label)
        raise UnsafeSelection(f'{label} selection contains unsupported characters; no input submitted.')
    if any(old != new and (old in PRESERVED or new in PRESERVED)
           for old, new in zip(original, converted)):
        _log_selection_rejection(original, converted, 'changed-boundary', label)
        raise UnsafeSelection(f'{label} structural boundaries must remain unchanged.')
    if mode == 'instant' and not any(c in PRESERVED for c in original):
        spans = [(0, len(original))] if original != converted else []
    else:
        spans = []
        for i, (old, new) in enumerate(zip(original, converted)):
            if old == new:
                continue
            if mode == 'instant' and spans and spans[-1][1] == i:
                spans[-1] = (spans[-1][0], i + 1)
            else:
                spans.append((i, i + 1))
    return [(a, b, tag_own_inputs(build_unicode_inputs(converted[a:b]))) for a, b in spans]


def convert_discord(reader, selection, focus_guard, window, before, after,
                    original, converted, delay_ms, mode, timing, *, label="Discord"):
    """Prove each actual keyboard selection using fresh prefix/text/suffix reads.

    This is not an atomic transaction. A failed submission may leave a partial
    edit. The original range is never reused to move or compare live endpoints.
    """
    logger = logging.getLogger('keyswitcher')
    edits = _plan(original, converted, mode, label)
    if not edits:
        return 'unchanged_text', 'Selected text does not require conversion.'
    element = selection.element
    initial = foreground_snapshot()
    if not initial or initial[0] != window or initial[3][0] != 'activity':
        return 'direct_unavailable', f'{label} route requires an active input monitor; no input submitted.'

    def guard():
        focus_guard()
        if foreground_snapshot() != initial:
            raise UnsafeSelection(f'{label} foreground or input changed.')

    def matches(document, prefix, selected='', suffix=''):
        guard()
        if reader.document_text(element) != document:
            return False
        if selected:
            try:
                fresh = reader.read(element)
                if (normalize_line_endings(fresh.text) != selected
                        or reader.document_context(fresh) != (prefix, suffix)):
                    return False
            except (NoSelection, SelectionUnavailable):
                return False
        elif reader.caret_prefix(element) != prefix:
            return False
        guard()
        return True

    def require(document, prefix, selected='', suffix=''):
        if not matches(document, prefix, selected, suffix):
            raise UnsafeSelection(f'{label} selection or document did not match.')

    def wait(document, prefix, selected='', suffix='', *, unchanged=False):
        deadline = time.monotonic() + ACK_TIMEOUT
        while True:
            guard()
            if unchanged and reader.document_text(element) != document:
                raise UnsafeSelection(f'{label} document changed during navigation.')
            if matches(document, prefix, selected, suffix):
                # Independently re-read the current selection/context immediately.
                require(document, prefix, selected, suffix)
                return
            if time.monotonic() >= deadline:
                raise UnsafeSelection(f'{label} editor did not acknowledge the expected state.')
            time.sleep(ACK_POLL)

    def navigate(key, count=1, *, extend=False):
        guard()
        send_unicode_inputs(build_navigation_inputs(key, count, extend=extend),
                            additional_keys=(key,))

    def move_over_sentinel(document, prefix, target):
        """A provider marker need not consume a physical Right-key step.

        Only advance through the already verified, unchanged gap. Never
        remove U+FEFF from document comparisons or correct an overshoot.
        """
        if not target.startswith(prefix):
            raise UnsafeSelection(f'{label} navigation target is invalid.')
        while prefix != target:
            require(document, prefix)
            navigate(RIGHT)
            deadline = time.monotonic() + ACK_TIMEOUT
            while True:
                guard()
                if reader.document_text(element) != document:
                    raise UnsafeSelection(f'{label} document changed during navigation.')
                observed = reader.caret_prefix(element)
                if observed is not None and observed != prefix:
                    if not observed.startswith(prefix) or not target.startswith(observed):
                        raise UnsafeSelection(f'{label} navigation exceeded the verified gap.')
                    require(document, observed)
                    prefix = observed
                    break
                if time.monotonic() >= deadline:
                    raise UnsafeSelection(f'{label} marker navigation was not acknowledged.')
                time.sleep(ACK_POLL)

    current = original
    position = None  # The initial full selection, not a collapsed caret.
    stage = 'initial-selection'
    index = 0
    try:
        require(before + current + after, before, current, after)
        require(before + current + after, before, current, after)
        for start, end, events in edits:
            index = start + 1
            document = before + current + after
            prefix, selected, suffix = before + current[:start], current[start:end], current[end:] + after
            if position is None and (start, end) == (0, len(original)):
                pass  # Instant whole single line: preserve the user's exact selection.
            else:
                if position is None:
                    stage = 'collapse'
                    require(document, before, current, after)
                    navigate(LEFT)
                    wait(document, before, unchanged=True)
                    position = 0
                stage = 'move'
                require(document, before + current[:position])
                if start > position:
                    if SENTINEL in current[position:start]:
                        stage = 'marker-gap'
                        move_over_sentinel(document, before + current[:position], prefix)
                    else:
                        navigate(RIGHT, start - position)
                        wait(document, prefix, unchanged=True)
                stage = 'select'
                require(document, prefix)
                navigate(RIGHT, end - start, extend=True)
                wait(document, prefix, selected, suffix, unchanged=True)
            stage = 'pre-write'
            require(document, prefix, selected, suffix)
            if mode == 'animated' and delay_ms:
                time.sleep(delay_ms / 1000)
            require(document, prefix, selected, suffix)
            guard()
            stage = 'submit'
            timing.submitted += 1
            send_unicode_inputs(events)
            current = current[:start] + converted[start:end] + current[end:]
            position = end
            stage = 'ack'
            wait(before + current + after, before + current[:position])
            timing.completed += 1
    except Exception as error:
        logger.warning(f'{label} navigation diagnostic: stage=%s character=%d submitted=%d verified=%d type=%s.',
                       stage, index, timing.submitted, timing.completed, type(error).__name__)
        if timing.submitted:
            raise InputVerificationError(f'{label} input stopped; inspect the document. Do not retry automatically.') from error
        raise UnsafeSelection(f'{label} navigation or selection could not be verified; no text input submitted.') from error
    return 'input_verified', f'{label} conversion verified by the editor.'
