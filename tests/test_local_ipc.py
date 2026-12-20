"""Exercise the real loopback transport without Windows API mocks."""
import json
import socket
from copy import deepcopy

import pytest
from config.settings import DEFAULT_SETTINGS
from services.local_ipc import LocalIPC


@pytest.fixture
def running(tmp_path):
    settings = deepcopy(DEFAULT_SETTINGS)
    settings['animation']['delay_ms'] = 100
    settings['hotkeys']['ru_to_en']['enabled'] = False
    service = LocalIPC(settings, tmp_path / 'ipc.json').start()
    try:
        yield service
    finally:
        service.close()


def request(service, **changes):
    descriptor = json.loads(service.path.read_text())
    message = {'version': 1, 'token': descriptor['token'], 'op': 'settings'}
    message.update(changes)
    with socket.create_connection(('127.0.0.1', descriptor['port']), timeout=2) as client:
        client.sendall((json.dumps(message) + '\n').encode())
        with client.makefile('rb') as file:
            return file.readline()


def test_shared_settings(running):
    assert running.server.server_address[0] == '127.0.0.1'
    assert json.loads(request(running)) == {'version': 1, 'running': True, 'animation': {'delay_ms': 100, 'mode': 'animated'}, 'enabled': {'en_to_ru': True, 'ru_to_en': False}}


@pytest.mark.parametrize('changes', [{'token': 'wrong'}, {'version': 2}, {'op': 'edit'}, {'text': 'test'}, {'token': 'я'}])
def test_rejected_requests(running, changes):
    assert request(running, **changes) == b''


def test_shutdown_and_new_token(running):
    path = running.path
    previous = json.loads(path.read_text())
    running.close()
    assert not path.exists()
    with pytest.raises(OSError):
        socket.create_connection(('127.0.0.1', previous['port']), timeout=0.5)
    running.start()
    assert json.loads(path.read_text())['token'] != previous['token']
