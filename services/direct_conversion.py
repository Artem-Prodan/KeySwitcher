"""Prepare direct input or an explicitly supported clipboard fallback."""
from dataclasses import dataclass
from typing import Callable
import time
import logging
from contextlib import contextmanager

import win32gui

from core.converter import convert_text
from system.editor_profiles import candidate_profile, experimental_profile
from system.foreground_route import window_executable
from system.win32_edit import EditEligibilityError, NativeEdit, convert_native_edit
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


def try_direct_conversion(source, target, window, *, delay_ms=0, omnibox_identity=None):
    timing = DirectTiming()
    status = "aborted"
    try:
        result = _try_direct_conversion(source, target, window, delay_ms=delay_ms, timing=timing, omnibox_identity=omnibox_identity)
        status = result.status
        return result
    finally:
        timing.report(status)

def _try_direct_conversion(source, target, window, *, delay_ms, timing, omnibox_identity=None):
    if type(delay_ms) is not int or not 0 <= delay_ms <= 150:
        raise ValueError("Invalid animation delay.")
    with timing.phase("prepare"):
        reader = SelectionReader.create()
        focus = reader.automation.GetFocusedElement()
        if not focus or focus.CurrentIsPassword or not focus.CurrentIsEnabled or not focus.CurrentHasKeyboardFocus:
            raise UnsafeSelection('Focused element is not eligible.')
        control_class = focus.CurrentClassName
        element = focus
        profile = None
        candidate = candidate_profile(control_class)
        # Discord UIA selection and character boundaries proved unstable in manual tests.
        if candidate == "discord":
            return DirectOutcome("direct_unavailable",
                "Discord editor is not supported; no input or clipboard operations were performed.")
        if omnibox_identity is None and candidate:
            try:
                profile = experimental_profile(control_class, window_executable(window),
                                               focus.CurrentControlType)
            except OSError:
                # No experimental write without a verified foreground executable.
                pass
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
        if native_candidate and omnibox_identity is None:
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
            return DirectOutcome(*convert_native_edit(native, source, target, delay_ms))
        try:
            selection = reader.read(focus)
        except NoSelection:
            return DirectOutcome('no_text', 'No selected text.')
        except SelectionUnavailable:
            if omnibox_identity is None and control_class == 'native-edit-context':
                return DirectOutcome('fallback', 'Selection is not exposed.', guard)
            return DirectOutcome('direct_unavailable', 'Editor does not expose a verified selection; clipboard was not accessed.')

        element = selection.element
        guard()
        # A read-only probe is not proof of editing compatibility. Experimental
        # profiles must match the foreground process and the exact focused provider.
        expected_class = ('OmniboxViewViews' if omnibox_identity is not None
                          else control_class if profile else 'RichEditD2DPT')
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
        try:
            steps = [(index, old, new, build_unicode_inputs(new))
                     for index, (old, new) in enumerate(zip(original, converted))
                     if old != new]
        except ValueError as error:
            raise UnsafeSelection("Selection is outside direct input limits.") from error
        before, after = reader.document_context(selection)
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
