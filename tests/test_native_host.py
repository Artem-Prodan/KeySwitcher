import io
import json
import struct
from integrations.native_host import serve, read_settings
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
    settings = {'animation': {'delay_ms': 80}, 'hotkeys': {'en_to_ru': {'enabled': True}, 'ru_to_en': {'enabled': False}}}
    server = LocalIPC(settings, path).start()
    try:
        result = exchange({'version': 1, 'op': 'settings'}, lambda: read_settings(path))
        assert result == {'version': 1, 'status': 'connected', 'settings': server.payload}
    finally:
        server.close()


def test_disconnected(tmp_path):
    assert exchange({'version': 1, 'op': 'settings'}, lambda: read_settings(tmp_path / 'missing'))['status'] == 'disconnected'


def test_invalid_request():
    def fail():
        raise AssertionError('Unexpected IPC access')
    for request in [{'version': 1, 'op': 'edit'}, {'version': True, 'op': 'settings'}, {'version': 1, 'op': 'settings', 'text': 'test'}]:
        assert exchange(request, fail)['status'] == 'invalid-request'


def test_bad_frame():
    for frame in [b'', struct.pack('<I', 4097), struct.pack('<I', 12) + b'{}']:
        output = io.BytesIO()
        serve(io.BytesIO(frame), output)
        assert output.getvalue() == b''


def test_bad_descriptor(tmp_path):
    path = tmp_path / 'ipc.json'
    path.write_text('{"version":1,"port":true,"token":"bad"}')
    assert read_settings(path) is None
