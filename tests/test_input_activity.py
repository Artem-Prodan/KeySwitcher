"""Pure interruption-policy tests; OS hook delivery still needs Windows."""
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from system import input_activity as activity
from services.conversion_router import ConversionRouter
from system.foreground_route import _native_omnibox_identity


@pytest.mark.parametrize('message', [0x0200, 0x020A, 0x020E])
def test_mouse_motion_and_wheels_are_not_interruptions(message):
    monitor = activity.InputActivity()
    monitor.observe('mouse', message)
    assert monitor.epoch == 0


@pytest.mark.parametrize('message', sorted(activity.MOUSE_BUTTON_MESSAGES))
def test_mouse_buttons_interrupt(message):
    monitor = activity.InputActivity()
    monitor.observe('mouse', message)
    assert monitor.epoch == 1


@pytest.mark.parametrize('message', sorted(activity.KEY_MESSAGES))
def test_keyboard_interrupts(message):
    monitor = activity.InputActivity()
    monitor.observe('keyboard', message)
    assert monitor.epoch == 1


def test_timestamp_fallback_and_monitor_loss_change_token():
    monitor = activity.InputActivity()
    with patch.object(activity, '_active', monitor):
        assert activity.activity_token(10) == ('timestamp', 10)
        monitor.running = True
        monitor.thread = SimpleNamespace(is_alive=lambda: True)
        assert activity.activity_token(10) == ('activity', 0)
        monitor.observe('mouse', activity.WM_MOUSEMOVE)
        assert activity.activity_token(11) == ('activity', 0)
        monitor.observe('keyboard', 0x100)
        assert activity.activity_token(12) == ('activity', 1)
        monitor.running = False
        assert activity.activity_token(12) == ('timestamp', 12)


def test_route_survives_motion_but_not_click_or_focus_change():
    monitor = activity.InputActivity()
    monitor.running = True
    monitor.thread = SimpleNamespace(is_alive=lambda: True)
    state = {'window': 10, 'last': 100}
    with patch.object(activity, '_active', monitor):
        snapshot = lambda family: (state['window'], 20, 30, activity.activity_token(state['last']), ())
        router = ConversionRouter(snapshot, {'en_to_ru': True}, 25)
        assert router.publish('chromium', 'en_to_ru', snapshot('chromium'))
        req = {
            'version': 1,
            'family': 'chromium',
            'client': 'a' * 32,
            'token': 'unused',
            'browser_pid': 20,
        }
        command = router.handle({**req, 'op': 'route_poll'})['command']
        guard = {**req, 'op': 'route_guard', 'id': command['id']}
        monitor.observe('mouse', activity.WM_MOUSEMOVE)
        state['last'] += 1
        assert router.handle(guard)['status'] == 'allowed'
        monitor.observe('mouse', 0x0201)
        assert router.handle(guard)['status'] == 'cancelled'
        router.handle({**req, 'op': 'route_finish', 'id': command['id'], 'result': 'stopped'})
        assert router.publish('chromium', 'en_to_ru', snapshot('chromium'))
        command = router.handle({**req, 'op': 'route_poll'})['command']
        state['window'] = 99
        assert router.handle({**req, 'op': 'route_guard', 'id': command['id']})['status'] == 'cancelled'


def node(cls, kind, parent=None, handle=0, pid=7, **overrides):
    return SimpleNamespace(**{'CurrentClassName': cls, 'CurrentControlType': kind,
        'CurrentNativeWindowHandle': handle, 'CurrentProcessId': pid,
        'CurrentHasKeyboardFocus': True, 'CurrentIsPassword': False, 'CurrentIsEnabled': True,
        'GetRuntimeId': lambda: [1, 2], 'parent': parent, **overrides})


def test_native_omnibox_only_in_verified_toolbar():
    auto = SimpleNamespace(RawViewWalker=SimpleNamespace(GetParentElement=lambda element: element.parent))
    root = node('Chrome_WidgetWin_1', 50032, handle=123)
    toolbar = node('ToolbarView', 50021, root)
    location = node('LocationBarView', 50033, toolbar)
    focus = node('OmniboxViewViews', 50004, location)
    assert _native_omnibox_identity(auto, focus, 123, 7) == (1, 2)
    assert _native_omnibox_identity(auto, focus, 999, 7) is None
    assert _native_omnibox_identity(auto, focus, 123, 9) is None
    assert _native_omnibox_identity(auto, node('OmniboxViewViews', 50004, root), 123, 7) is None
    doc = node('page', 50030, root)
    fake = node('OmniboxViewViews', 50004, node('LocationBarView', 50033, doc))
    assert _native_omnibox_identity(auto, fake, 123, 7) is None
    assert _native_omnibox_identity(auto, node('OmniboxViewViews', 50004, location, CurrentIsPassword=True), 123, 7) is None
    assert _native_omnibox_identity(auto, node('OmniboxViewViews', 50004, location, CurrentHasKeyboardFocus=False), 123, 7) is None


@pytest.mark.parametrize('flags, marker, expected', [
    (0x10, activity.OWN_INPUT_MARKER, 0),
    (0, activity.OWN_INPUT_MARKER, 1),
    (0x10, 0, 1),
    (0, 0, 1),
])
def test_only_tagged_injected_keyboard_events_are_excluded(flags, marker, expected):
    monitor = activity.InputActivity()
    monitor.observe('keyboard', 0x100, flags=flags, extra_info=marker)
    assert monitor.epoch == expected
    monitor.observe('mouse', 0x201, flags=flags, extra_info=marker)
    assert monitor.epoch == expected + 1
