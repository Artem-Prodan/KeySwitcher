"""Native frames and the real bounded TCP bridge."""
import io
import json
import struct
from unittest.mock import patch

import pytest

from integrations.native_host import serve, read_settings, request_route
from services.local_ipc import LocalIPC


def exchange(request, getter):
    body = json.dumps(request).encode()
    dest = io.BytesIO()
    serve(io.BytesIO(struct.pack('<I', len(body)) + body), dest, getter)
    data = dest.getvalue()
    assert struct.unpack('<I', data[:4])[0] == len(data[4:])
    return json.loads(data[4:])


def test_connected(tmp_path):
    path = tmp_path / 'ipc.json'
    settings = {'animation': {'delay_ms': 80}, 'hotkeys': {
        'en_to_ru': {'enabled': True}, 'ru_to_en': {'enabled': False}}}
    server = LocalIPC(settings, path).start()
    try:
        result = exchange({'version': 1, 'op': 'settings'}, lambda: read_settings(path))
        assert result == {'version': 1, 'status': 'connected', 'settings': server.payload}
    finally:
        server.close()


def test_disconnected(tmp_path):
    assert exchange({'version': 1, 'op': 'settings'},
                    lambda: read_settings(tmp_path / 'missing'))['status'] == 'disconnected'


@pytest.mark.parametrize('request_data', [
    {'version': 1, 'op': 'edit'},
    {'version': True, 'op': 'settings'},
    {'version': 1, 'op': 'settings', 'text': 'test'},
], ids=['unknown-op', 'bad-version', 'extra-payload'])
def test_invalid_request(request_data):
    def fail():
        raise AssertionError('Unexpected IPC access')
    assert exchange(request_data, fail)['status'] == 'invalid-request'


@pytest.mark.parametrize('frame', [b'', struct.pack('<I', 4097), struct.pack('<I', 12) + b'{}'],
                         ids=['eof', 'oversize', 'truncated'])
def test_bad_frame(frame):
    output = io.BytesIO()
    serve(io.BytesIO(frame), output)
    assert output.getvalue() == b''


@pytest.mark.parametrize('content', [
    '{"version":1,"port":true,"token":"bad"}',
    '{"version":1,"port":1234,"token":"bad"}',
    '{ invalid json }',
    ' ' * 1025,
], ids=['bad-port', 'bad-token', 'malformed', 'oversize'])
def test_bad_descriptor(tmp_path, content):
    path = tmp_path / 'ipc.json'
    path.write_text(content, encoding='utf-8')
    with patch('integrations.native_host.socket.create_connection') as connect:
        assert read_settings(path) is None
        assert request_route({'version': 1, 'op': 'route_poll', 'client': 'a' * 32}, path) is None
    connect.assert_not_called()


def test_settings_browser_binding_status():
    body = json.dumps({'version':1,'op':'settings'}).encode()
    for bound in (True, False):
        destination = io.BytesIO()
        settings = {'version':1,'running':True,'animation':{'delay_ms':25},'enabled':{'en_to_ru':True,'ru_to_en':True}}
        assert serve(io.BytesIO(struct.pack('<I', len(body)) + body), destination,
                     getter=lambda:settings, binding_getter=lambda:bound)
        assert json.loads(destination.getvalue()[4:]) == {'version':1,'status':'connected','settings':settings,'browser_bound':bound}

def test_instant_settings_roundtrip(tmp_path):
    settings = {'animation': {'delay_ms': 80, 'mode': 'instant'}, 'hotkeys': {
        'en_to_ru': {'enabled': True}, 'ru_to_en': {'enabled': True}}}
    service = LocalIPC(settings, tmp_path / 'ipc.json').start()
    try:
        assert read_settings(service.path)['animation']['mode'] == 'instant'
    finally:
        service.close()
