"""Prepare direct input or an explicitly supported clipboard fallback."""
from dataclasses import dataclass
from typing import Callable
import time
import logging
from contextlib import contextmanager

import win32gui

from core.converter import convert_text
from services.discord_conversion import convert_discord
from system.editor_profiles import candidate_profile, experimental_profile
from system.foreground_route import window_executable, foreground_snapshot
from system.realbox import RealboxReader, focused_identity
from system.win32_edit import (
    EditEligibilityError, NativeEdit, NativeNotepadEdit, State, split_at, units,
    convert_native_edit,
)
from system.ui_automation import SelectionReader, SelectionUnavailable, NoSelection, UnsafeSelection
from system.unicode_input import (
    build_unicode_inputs, send_unicode_inputs, normalize_line_endings,
    InputVerificationError,
)


@dataclass(frozen=True)
class DirectOutcome:
    status: str
    message: str
    fallback_guard: Callable[[], None] | None = None


ACK_TIMEOUT = 0.75
ACK_POLL_INTERVAL = 0.02


def wait_for_edit(reader, element, guard, expected_document, expected_prefix):
    """Do not submit the next character until the editor acknowledges this one."""
    deadline = time.monotonic() + ACK_TIMEOUT
    while True:
        guard()
        if (reader.document_text(element) == expected_document
                and reader.caret_prefix(element) == expected_prefix):
            guard()
            return
        if time.monotonic() >= deadline:
            raise InputVerificationError("Editor did not acknowledge input.")
        time.sleep(ACK_POLL_INTERVAL)


class DirectTiming:
    """Collect aggregate elapsed times only; never retain document text."""

    def __init__(self):
        self.logger = logging.getLogger("keyswitcher")
        self.enabled = self.logger.isEnabledFor(logging.DEBUG)
        self.totals = {name: 0.0 for name in (
            "prepare", "validate", "locate", "select", "animation", "submit", "ack"
        )}
        self.completed = 0
        self.submitted = 0
        self.started = time.perf_counter() if self.enabled else 0.0

    @contextmanager
    def phase(self, name):
        if not self.enabled:
            yield
            return
        started = time.perf_counter()
        try:
            yield
        finally:
            self.totals[name] += time.perf_counter() - started

    def report(self, status):
        if self.enabled:
            elapsed = (time.perf_counter() - self.started) * 1000
            self.logger.debug(
                "direct_perf: status=%s submitted=%d verified=%d total_ms=%.1f "
                "prepare_ms=%.1f validate_ms=%.1f locate_ms=%.1f select_ms=%.1f "
                "animation_ms=%.1f submit_ms=%.1f ack_ms=%.1f",
                status, self.submitted, self.completed, elapsed,
                *(value * 1000 for value in self.totals.values())
            )


def _telegram_instant_multiline(reader, selection, guard, before, after, original, converted, timing):
    """Replace verified changed spans without typing line breaks or untouched characters."""
    if len(original) > 256:
        raise UnsafeSelection('Experimental selection exceeds 256 characters.')
    element = selection.element
    # Build all input batches and verify all boundaries before the first write.
    runs = []
    index = 0
    while index < len(original):
        if original[index] == converted[index]:
            index += 1
            continue
        start = index
        while index < len(original) and original[index] != converted[index]:
            index += 1
        try:
            events = build_unicode_inputs(converted[start:index])
        except ValueError as error:
            raise UnsafeSelection('Selection is outside direct input limits.') from error
        guard()
        reader.verified_span(element, before + original[:start], original[start:index], original[index:] + after)
        runs.append((start, index, events))
    reader.revalidate(selection, expected_context=(before, after))
    guard()
    current = original
    previous_caret = None
    for start, end, events in runs:
        try:
            guard()
            if previous_caret is not None and reader.caret_prefix(element) != previous_caret:
                raise UnsafeSelection('Caret moved during conversion.')
            prefix, suffix = before + current[:start], current[end:] + after
            span = reader.verified_span(element, prefix, current[start:end], suffix)
            guard()
            if previous_caret is None:
                reader.revalidate(selection, expected_context=(before, after))
            elif reader.caret_prefix(element) != previous_caret:
                raise UnsafeSelection('Caret moved before span selection.')
            reader.select_character(span, expected_context=(prefix, suffix))
            guard()
            with timing.phase('submit'):
                timing.submitted += 1
                send_unicode_inputs(events)
            current = current[:start] + converted[start:end] + current[end:]
            previous_caret = prefix + converted[start:end]
            with timing.phase('ack'):
                wait_for_edit(reader, element, guard, before + current + after, previous_caret)
            timing.completed += 1
        except Exception as error:
            if timing.submitted == 0 and isinstance(error, UnsafeSelection):
                raise
            raise InputVerificationError('Instant Telegram span could not be verified; check the document. Do not retry automatically.') from error
    return DirectOutcome('input_verified', 'Instant Telegram spans verified by the editor.')


def _try_notepad_native(reader, selection, guard, window, focus, before, after,
                        source, target, timing):
    """Choose a native RichEdit route only after independent, read-only checks.

    None means no native editing was attempted and the original UIA selection
    is still valid. Never use the Unicode fallback after a native edit attempt.
    """
    logger = logging.getLogger('keyswitcher')
    element = selection.element
    try:
        if window_executable(window) != 'notepad.exe':
            return None
        editor = NativeNotepadEdit(window, focus, guard)
        initial = editor.state()
        prefix, original, suffix = split_at(initial.text, initial.start, initial.end)
        if tuple(map(normalize_line_endings, (prefix, original, suffix))) != (
                before, normalize_line_endings(selection.text), after):
            raise UnsafeSelection('Native and UIA selection contexts differ.')
        converted = convert_text(original, source, target)
        if not original or len(original) > 256 or len(original) != len(converted):
            raise UnsafeSelection('Native Notepad selection outside limits.')
        if units(original) != units(converted):
            raise UnsafeSelection('Native Notepad replacement changes offsets.')
        # A plain single-line selection can be replaced once. For multiline
        # selections leave CR/LF, tabs and untouched characters in place.
        if not any(c in original for c in '\r\n\t'):
            runs = [(0, len(original))]
        else:
            runs = []
            i = 0
            while i < len(original):
                if original[i] == converted[i]:
                    i += 1
                    continue
                start = i
                while i < len(original) and original[i] != converted[i]:
                    i += 1
                runs.append((start, i))
        for start, end in runs:
            replacement = converted[start:end]
            # Reuse the Unicode input validator for control-character/length
            # constraints, but never send its generated keyboard events.
            build_unicode_inputs(replacement)
            if units(original[start:end]) != units(replacement):
                raise UnsafeSelection('Native Notepad span changes offsets.')
            if (start, end) != (0, len(original)):
                reader.verified_span(element, normalize_line_endings(prefix + original[:start]),
                                     original[start:end], normalize_line_endings(original[end:] + suffix))
        reader.revalidate(selection, expected_context=(before, after))
        if editor.state() != initial:
            raise UnsafeSelection('Native Notepad selection changed.')
    except Exception as error:
        # Read-only probe failed. Re-prove the original selection before the
        # existing zero-delay strategy can run; do not mask a changed document.
        guard()
        reader.revalidate(selection, expected_context=(before, after))
        logger.debug('Native Notepad Instant unavailable (%s); no native edit attempted.',
                     error.reason if isinstance(error, EditEligibilityError) else type(error).__name__)
        return None

    logger.info('Instant requested: Notepad uses verified native RichEdit replacement.')
    current, expected_state = original, initial
    for start, end in runs:
        try:
            guard()
            if editor.state() != expected_state:
                raise UnsafeSelection('Native Notepad state changed.')
            left, right = prefix + current[:start], current[end:] + suffix
            selected = current[start:end]
            a, b = units(left), units(left + selected)
            chosen = State(prefix + current + suffix, a, b)
            if expected_state != chosen:
                span = reader.verified_span(element, normalize_line_endings(left), selected,
                                            normalize_line_endings(right))
                editor.select(a, b)
            else:
                # No selection mutation for a whole single-line selection.
                span = selection
            if editor.state() != chosen:
                raise UnsafeSelection('Native Notepad span selection changed.')
            reader.revalidate(span, expected_context=(normalize_line_endings(left),
                                                     normalize_line_endings(right)))
            if editor.state() != chosen:
                raise UnsafeSelection('Native Notepad selection changed before replacement.')
            replacement = converted[start:end]
            timing.submitted += 1
            editor.replace(replacement)
            current = current[:start] + replacement + current[end:]
            caret = units(left + replacement)
            expected_state = State(prefix + current + suffix, caret, caret)
            wait_for_edit(reader, element, guard, normalize_line_endings(expected_state.text),
                          normalize_line_endings(left + replacement))
            if editor.state() != expected_state:
                raise UnsafeSelection('Native Notepad replacement not confirmed.')
            timing.completed += 1
        except Exception as error:
            # Even an uncertain native selection or write must not trigger the
            # old route. A timeout does not mean that a write did not happen.
            if timing.submitted == 0:
                raise UnsafeSelection('Native Notepad selection could not be verified; no replacement submitted.') from error
            raise InputVerificationError('Native Notepad replacement could not be verified; check the document. Do not retry automatically.') from error
    return DirectOutcome('input_verified', 'Native Notepad Instant replacement verified by the editor.')


def try_direct_conversion(source, target, window, *, delay_ms=0, omnibox_identity=None, mode="animated", realbox_identity=None):
    timing = DirectTiming()
    status = "aborted"
    try:
        result = _try_direct_conversion(source, target, window, delay_ms=delay_ms, timing=timing, omnibox_identity=omnibox_identity, mode=mode, realbox_identity=realbox_identity)
        status = result.status
        return result
    finally:
        timing.report(status)

def _try_direct_conversion(source, target, window, *, delay_ms, timing, omnibox_identity=None, mode="animated", realbox_identity=None):
    if mode not in ("animated", "instant"):
        raise ValueError("Invalid conversion mode.")
    if type(delay_ms) is not int or not 0 <= delay_ms <= 150:
        raise ValueError("Invalid animation delay.")
    with timing.phase("prepare"):
        reader = SelectionReader.create()
        focus = reader.automation.GetFocusedElement()
        if not focus or focus.CurrentIsPassword or not focus.CurrentIsEnabled or not focus.CurrentHasKeyboardFocus:
            raise UnsafeSelection('Focused element is not eligible.')
        realbox_snapshot = None
        if realbox_identity is not None:
            realbox_snapshot = foreground_snapshot()
            if (not realbox_snapshot or realbox_snapshot[0] != window
                    or realbox_snapshot[3][0] != 'activity'):
                raise UnsafeSelection('Realbox requires verified foreground and input monitor.')
            base = reader
            def identity_check(node):
                return focused_identity(base, node, window_executable(window))
            if identity_check(focus) != realbox_identity:
                raise UnsafeSelection('Realbox identity changed.')
            reader = RealboxReader(base, realbox_identity, identity_check)
        control_class = focus.CurrentClassName
        element = focus
        profile = None
        candidate = candidate_profile(control_class)
        if omnibox_identity is None and realbox_identity is None and candidate:
            try:
                profile = experimental_profile(control_class, window_executable(window),
                                               focus.CurrentControlType)
            except OSError:
                # No experimental write without a verified foreground executable.
                pass
        if candidate == "discord" and profile != "discord":
            return DirectOutcome("direct_unavailable",
                "Discord editor identity could not be verified; no input or clipboard operations performed.")
        if omnibox_identity is not None:
            if (control_class != 'OmniboxViewViews' or focus.CurrentControlType != 50004
                    or tuple(focus.GetRuntimeId()) != omnibox_identity):
                raise UnsafeSelection('Native browser address field changed.')

        def guard():
            if win32gui.GetForegroundWindow() != window:
                raise UnsafeSelection('Active window changed.')
            current = reader.automation.GetFocusedElement()
            if (not current or not reader.automation.CompareElements(focus, current)
                    or current.CurrentIsPassword or not current.CurrentIsEnabled
                    or not current.CurrentHasKeyboardFocus):
                raise UnsafeSelection('Focused element changed or is not eligible.')
            reader.validate_provider(current, element)
            if realbox_snapshot is not None and foreground_snapshot() != realbox_snapshot:
                raise UnsafeSelection('Realbox foreground or input changed.')

        guard()
        native_candidate = control_class == 'Edit'
        if control_class == 'UIRenameTextElement' and omnibox_identity is None:
            try:
                native_candidate = (window_executable(window) == 'explorer.exe'
                                    and focus.CurrentControlType == 50004)
            except OSError:
                native_candidate = False
            if not native_candidate:
                return DirectOutcome('direct_unavailable',
                    'Explorer rename field identity could not be verified; no clipboard access.')
        if native_candidate and omnibox_identity is None and realbox_identity is None:
            try:
                native = NativeEdit(window, focus, guard)
            except EditEligibilityError as error:
                logging.getLogger('keyswitcher').warning(
                    'Win32 Edit eligibility diagnostic: reason=%s.', error.reason)
                return DirectOutcome('direct_unavailable',
                    'Native Win32 Edit eligibility could not be verified; no clipboard access.')
            except Exception as error:
                logging.getLogger('keyswitcher').warning(
                    'Win32 Edit eligibility diagnostic: reason=api-exception type=%s.',
                    type(error).__name__)
                return DirectOutcome('direct_unavailable',
                    'Native Win32 Edit eligibility could not be verified; no clipboard access.')
            logging.getLogger('keyswitcher').info('Native Win32 Edit route (experimental).')
            if mode == "instant":
                return DirectOutcome(*convert_native_edit(native, source, target, delay_ms, mode=mode))
            return DirectOutcome(*convert_native_edit(native, source, target, delay_ms))
        try:
            selection = reader.read(focus)
        except NoSelection:
            return DirectOutcome('no_text', 'No selected text.')
        except SelectionUnavailable:
            if mode == 'animated' and omnibox_identity is None and realbox_identity is None and control_class == 'native-edit-context':
                return DirectOutcome('fallback', 'Selection is not exposed.', guard)
            return DirectOutcome('direct_unavailable', 'Editor does not expose a verified selection; clipboard was not accessed.')

        element = selection.element
        guard()
        # A read-only probe is not proof of editing compatibility. Experimental
        # profiles must match the foreground process and the exact focused provider.
        expected_class = ('OmniboxViewViews' if omnibox_identity is not None
                          else control_class if profile or realbox_identity is not None else 'RichEditD2DPT')
        if (control_class != expected_class or element.CurrentClassName != expected_class
                or not reader.automation.CompareElements(focus, element)):
            return DirectOutcome('direct_unavailable',
                'Direct editing is not validated for this provider; no input or clipboard operations were performed.')
        converted = convert_text(selection.text, source, target)
        if converted == selection.text:
            return DirectOutcome('unchanged_text', 'Selected text does not require conversion.')
        # Layout conversion is a one-to-one mapping. Keep line endings, spaces,
        # unchanged characters and the rest of the selection in place.
        original = normalize_line_endings(selection.text)
        converted = normalize_line_endings(converted)
        if len(original) != len(converted):
            raise UnsafeSelection("Conversion changes the number of characters.")
        before, after = reader.document_context(selection)
        if realbox_identity is not None:
            # Single-line search field. Use the already-tested navigation path
            # with a reader restricted to this exact verified search field.
            if len(original) > 256 or any(c in before + original + after for c in ('\n', '\r', '\t')):
                raise UnsafeSelection('Unsupported Realbox selection.')
            return DirectOutcome(*convert_discord(reader, selection, guard, window, before, after,
                                                   original, converted, delay_ms, mode, timing,
                                                   label='Realbox'))
        if profile == 'discord':
            logging.getLogger('keyswitcher').info('Experimental Discord keyboard-navigation route (%s).', mode)
            return DirectOutcome(*convert_discord(reader, selection, guard, window, before, after,
                                                   original, converted, delay_ms, mode, timing))
        # Select the safe strategy before any edit. Never batch input in Notepad.
        notepad_fast_path = mode == "instant" and expected_class == 'RichEditD2DPT'
        telegram_multiline = (mode == "instant" and profile == "telegram"
                              and any(c in original for c in ("\n", "\r", "\t")))
        if notepad_fast_path:
            native_result = _try_notepad_native(reader, selection, guard, window, focus,
                                                before, after, source, target, timing)
            if native_result is not None:
                return native_result
            delay_ms = 0
            logging.getLogger('keyswitcher').info(
                'Instant requested: Notepad uses verified character input with zero animation delay.')
        if telegram_multiline:
            logging.getLogger('keyswitcher').info(
                'Instant requested: Telegram multiline uses verified Unicode spans.')
            return _telegram_instant_multiline(reader, selection, guard, before, after, original, converted, timing)
        if mode == "instant" and not notepad_fast_path:
            # A single SendInput batch is not an atomic editor transaction.
            # Never send control characters or re-submit an unacknowledged batch.
            if len(original) > 256 or any(c in original for c in ('\n', '\r', '\t')):
                return DirectOutcome('direct_unavailable',
                    'Instant UIA requires a single-line selection of at most 256 characters; use Animated mode.')
            if (omnibox_identity is not None or profile in ('windows_search', 'explorer_address')) and any(
                    c in before + original + after for c in ('\n', '\r', '\t')):
                raise UnsafeSelection('Unsupported single-line system field.')
            try:
                events = build_unicode_inputs(converted)
            except ValueError:
                return DirectOutcome('direct_unavailable', 'Instant Unicode input is not supported for this selection.')
            reader.revalidate(selection, expected_context=(before, after))
            guard()
            try:
                with timing.phase('submit'):
                    timing.submitted += 1
                    send_unicode_inputs(events)
                with timing.phase('ack'):
                    wait_for_edit(reader, element, guard, before + converted + after, before + converted)
                timing.completed += 1
            except Exception as error:
                raise InputVerificationError('Instant Unicode input could not be verified; check the document. Do not retry automatically.') from error
            return DirectOutcome('input_verified', 'Instant Unicode conversion verified by the editor.')
        try:
            steps = [(index, old, new, build_unicode_inputs(new))
                     for index, (old, new) in enumerate(zip(original, converted))
                     if old != new]
        except ValueError as error:
            raise UnsafeSelection("Selection is outside direct input limits.") from error
        if omnibox_identity is not None:
            # Experimental native toolbar path: require all character ranges before
            # the first write. Do not edit long or multiline address-field selections.
            if len(original) > 256 or any(c in before + original + after for c in ('\n', '\r', '\t')):
                raise UnsafeSelection('Unsupported browser address-field selection.')
            for index, old, _, _ in steps:
                guard()
                reader.character_range(element, before + original[:index], old,
                                       original[index + 1:] + after)
        if profile:
            # Bound the initial compatibility trial and prove every changed range
            # before touching the document. Revalidate each range again at write time.
            if len(original) > 256:
                raise UnsafeSelection('Experimental selection exceeds 256 characters.')
            if profile in ('windows_search', 'explorer_address') and any(
                    c in before + original + after for c in ('\n', '\r', '\t')):
                raise UnsafeSelection('Unsupported single-line system field.')
            for index, old, _, _ in steps:
                guard()
                reader.character_range(element, before + original[:index], old,
                                       original[index + 1:] + after)
            logging.getLogger('keyswitcher').info(
                'Experimental UIA route (%s).', profile)
        # Context revalidation checks both the exact selection and full document.
        reader.revalidate(selection, expected_context=(before, after))
        guard()

    current = original
    previous_caret = None
    submitted = 0
    for index, old, new, events in steps:
        try:
            with timing.phase("validate"):
                guard()
                if previous_caret is not None and reader.caret_prefix(element) != previous_caret:
                    raise UnsafeSelection("Caret moved during conversion.")
                prefix = before + current[:index]
                suffix = current[index + 1:] + after
            with timing.phase("locate"):
                # character_range checks the entire expected document itself.
                character = reader.character_range(element, prefix, old, suffix)
            with timing.phase("validate"):
                guard()
                if previous_caret is None:
                    reader.revalidate(selection, expected_context=(before, after))
                elif reader.caret_prefix(element) != previous_caret:
                    raise UnsafeSelection("Caret moved before character selection.")
            with timing.phase("select"):
                # Selection verification includes the full document context.
                reader.select_character(character, expected_context=(prefix, suffix))
                guard()
            if delay_ms:
                with timing.phase("animation"):
                    time.sleep(delay_ms / 1000)
                with timing.phase("validate"):
                    guard()
                    reader.revalidate(character, expected_context=(prefix, suffix))
                    guard()
            # Never submit the next character until the previous one is verified.
            with timing.phase("submit"):
                submitted += 1
                timing.submitted += 1
                send_unicode_inputs(events)
            current = current[:index] + new + current[index + 1:]
            previous_caret = prefix + new
            with timing.phase("ack"):
                wait_for_edit(reader, element, guard, before + current + after, previous_caret)
            timing.completed += 1
        except Exception as error:
            if submitted == 0 and isinstance(error, UnsafeSelection):
                raise
            raise InputVerificationError(
                f"Direct input stopped at character {index + 1}; check the document."
            ) from error
    return DirectOutcome('input_verified', 'Direct Unicode conversion verified by the editor.')
