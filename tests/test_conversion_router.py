"""One-shot routing and real transport tests; no Windows API needed."""
import io
import json
import socket
import struct
from copy import deepcopy

import pytest
from config.settings import DEFAULT_SETTINGS
from integrations.native_host import request_route, serve
from services.conversion_router import ConversionRouter
from services.local_ipc import LocalIPC
from system.foreground_route import family_for_executable

CLIENT = 'a' * 32
OTHER = 'b' * 32
TARGET = (10, 20, 30, 40, (1, 2))


def req(op, family='vscode', client=CLIENT, **extra):
    return {'version': 1, 'token': 'unused-in-direct-test', 'op': op, 'family': family, 'client': client,
            **({'browser_pid': TARGET[1]} if family == 'chromium' else {}), **extra}


@pytest.fixture
def route():
    state = {'target': TARGET, 'time': 100.0}
    router = ConversionRouter(lambda family: state['target'], {'en_to_ru': True, 'ru_to_en': False}, 25,
                              clock=lambda: state['time'])
    return router, state


def test_claim_once_and_owner_only(route):
    router, _ = route
    assert router.publish('vscode', 'en_to_ru', TARGET)
    assert router.handle(req('route_poll', family='chromium'))['status'] == 'idle'
    ticket = router.handle(req('route_poll'))['command']
    assert ticket['direction'] == 'en_to_ru' and ticket['delay_ms'] == 25
    assert router.handle(req('route_poll', client=OTHER))['status'] == 'idle'
    assert router.handle(req('route_guard', client=OTHER, id=ticket['id']))['status'] == 'cancelled'
    assert router.handle(req('route_finish', client=OTHER, id=ticket['id'], result='verified'))['status'] == 'ignored'
    assert router.handle(req('route_guard', id=ticket['id']))['status'] == 'allowed'
    assert router.handle(req('route_finish', id=ticket['id'], result='verified'))['status'] == 'finished'
    assert not router.busy()
    assert router.handle(req('route_guard', id=ticket['id']))['status'] == 'cancelled'


def test_busy_and_disabled(route):
    router, _ = route
    assert not router.publish('vscode', 'ru_to_en', TARGET)
    assert router.publish('vscode', 'en_to_ru', TARGET)
    assert not router.publish('chromium', 'en_to_ru', TARGET)
    assert router.busy()


def test_unclaimed_expires(route):
    router, state = route
    assert router.publish('vscode', 'en_to_ru', TARGET)
    state['time'] += 2.1
    assert router.handle(req('route_poll'))['status'] == 'idle'
    assert not router.busy()


def test_changed_focus_before_claim(route):
    router, state = route
    assert router.publish('vscode', 'en_to_ru', TARGET)
    state['target'] = (99, 20, 30, 40, (1, 2))
    assert router.handle(req('route_poll'))['status'] == 'idle'
    assert not router.busy()


def test_changed_input_after_claim_is_permanent(route):
    router, state = route
    assert router.publish('vscode', 'en_to_ru', TARGET)
    ticket = router.handle(req('route_poll'))['command']
    state['target'] = (10, 20, 30, 41, (1, 2))
    assert router.handle(req('route_guard', id=ticket['id']))['status'] == 'cancelled'
    state['target'] = TARGET
    assert router.handle(req('route_guard', id=ticket['id']))['status'] == 'cancelled'
    assert router.handle(req('route_finish', id=ticket['id'], result='stopped'))['status'] == 'finished'


def test_lease_renewal_and_expiry(route):
    router, state = route
    assert router.publish('vscode', 'en_to_ru', TARGET)
    ticket = router.handle(req('route_poll'))['command']
    state['time'] += 3
    assert router.handle(req('route_guard', id=ticket['id']))['status'] == 'allowed'
    state['time'] += 4.1
    assert router.handle(req('route_guard', id=ticket['id']))['status'] == 'cancelled'
    assert not router.busy()


def test_close_cancels_active(route):
    router, _ = route
    assert router.publish('vscode', 'en_to_ru', TARGET)
    ticket = router.handle(req('route_poll'))['command']
    router.close()
    assert router.handle(req('route_guard', id=ticket['id']))['status'] == 'cancelled'
    assert not router.publish('vscode', 'en_to_ru', TARGET)


@pytest.mark.parametrize('bad', [{'text': 'test'}, {'client': 'bad'}, {'family': 'unknown'}, {'version': True}, {'op': 'edit'}])
def test_unexpected_payload_rejected(route, bad):
    router, _ = route
    request = req('route_poll'); request.update(bad)
    assert router.handle(request)['status'] == 'invalid-request'


def test_tcp_and_native_host_route(tmp_path, route):
    router, _ = route
    path = tmp_path / 'ipc.json'
    ipc = LocalIPC(deepcopy(DEFAULT_SETTINGS), path, router=router).start()
    try:
        assert router.publish('chromium', 'en_to_ru', TARGET)
        poll = {'version': 1, 'op': 'route_poll', 'client': CLIENT}
        assert request_route(poll, path, browser_pid=99)['status'] == 'idle'
        ticket = request_route(poll, path, browser_pid=TARGET[1])['command']
        assert request_route({**poll, 'op': 'route_guard', 'id': ticket['id']}, path, browser_pid=TARGET[1])['status'] == 'allowed'
        assert request_route({**poll, 'op': 'route_finish', 'id': ticket['id'], 'result': 'verified'}, path, browser_pid=TARGET[1])['status'] == 'finished'
        assert not router.busy()
        assert request_route({**poll, 'text': 'not permitted'}, path, browser_pid=TARGET[1]) is None
        descriptor = json.loads(path.read_text())
        bad = {**req('route_poll'), 'token': 'bad'}
        with socket.create_connection(('127.0.0.1', descriptor['port']), timeout=2) as client:
            client.sendall((json.dumps(bad)+'\n').encode()); assert client.recv(1024) == b''
    finally:
        ipc.close()


def test_native_host_multiple_frames():
    request = {'version': 1, 'op': 'route_poll', 'client': CLIENT}
    payload = json.dumps(request).encode()
    frame = struct.pack('<I', len(payload)) + payload
    src, dst = io.BytesIO(frame + frame), io.BytesIO()
    count = 0
    while serve(src, dst, route_getter=lambda r: {'version': 1, 'status': 'idle'}):
        count += 1
    assert count == 2
    data = io.BytesIO(dst.getvalue())
    for _ in range(2):
        size = struct.unpack('<I', data.read(4))[0]
        assert json.loads(data.read(size)) == {'version': 1, 'status': 'idle'}
    assert data.read() == b''


@pytest.mark.parametrize('path, family', [(r'C:\\Program Files\\Microsoft VS Code\\Code.exe','vscode'), ('chrome.exe','chromium'), ('CCleanerBrowser.exe','chromium'), ('msedge.exe','chromium'), ('notepad.exe',None), ('unknown.exe',None)])
def test_process_classification(path, family):
    assert family_for_executable(path) == family


def test_main_editor_pane_not_auxiliary_widget():
    from types import SimpleNamespace
    from system.foreground_route import _editor_pane
    def node(classes, parent=None, automation_id=''):
        return SimpleNamespace(CurrentClassName=classes, CurrentProcessId=7, CurrentAutomationId=automation_id, parent=parent)
    automation = SimpleNamespace(RawViewWalker=SimpleNamespace(GetParentElement=lambda element: element.parent))
    part = node('part editor', automation_id='workbench.parts.editor')
    main = node('editor-instance', part)
    monaco = node('monaco-editor', main)
    assert _editor_pane(automation, node('native-edit-context', monaco))
    assert not _editor_pane(automation, node('native-edit-context', node('monaco-editor', node('peekview-widget', monaco))))
    assert not _editor_pane(automation, node('native-edit-context', node('monaco-editor', node('sidebar'))))


def test_other_browser_cannot_claim_guard_or_finish(route):
    router, _ = route
    assert router.publish('chromium', 'en_to_ru', TARGET)
    assert router.handle(req('route_poll', family='chromium', browser_pid=99))['status'] == 'idle'
    command = router.handle(req('route_poll', family='chromium'))['command']
    assert router.handle(req('route_guard', family='chromium', browser_pid=99, id=command['id']))['status'] == 'cancelled'
    assert router.handle(req('route_finish', family='chromium', browser_pid=99, id=command['id'], result='stopped'))['status'] == 'ignored'
    assert router.handle(req('route_guard', family='chromium', id=command['id']))['status'] == 'allowed'
    assert router.handle(req('route_finish', family='chromium', id=command['id'], result='verified'))['status'] == 'finished'


@pytest.mark.parametrize('pid', [None, 0, -1, True, '20', 2**32])
def test_invalid_browser_pid(route, pid):
    router, _ = route
    assert router.publish('chromium', 'en_to_ru', TARGET)
    assert router.handle(req('route_poll', family='chromium', browser_pid=pid))['status'] == 'invalid-request'


def test_old_chromium_route_without_pid_rejected(route):
    router, _ = route
    assert router.publish('chromium', 'en_to_ru', TARGET)
    request = req('route_poll', family='chromium'); del request['browser_pid']
    assert router.handle(request)['status'] == 'invalid-request'
    assert router.handle(req('route_poll', family='chromium'))['status'] == 'command'

def test_instant_mode_is_transmitted_to_route():
    router = ConversionRouter(lambda family: TARGET, {'en_to_ru': True}, 150, mode='instant')
    assert router.publish('chromium', 'en_to_ru', TARGET)
    assert router.handle(req('route_poll', family='chromium'))['command']['mode'] == 'instant'
