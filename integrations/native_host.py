"""Chromium Native Messaging bridge: settings and authenticated routing metadata only."""
import json
import os
import re
import socket
import struct
import sys
from pathlib import Path

HOST_NAME = 'com.keyswitcher.desktop'
MAX_FRAME = 4096


def _exchange(fields, path=None):
    """Use the shared bounded loopback transport for settings and route requests."""
    try:
        path = Path(path) if path is not None else Path(os.environ['LOCALAPPDATA']) / 'KeySwitcher' / 'ipc-v1.json'
        with path.open('rb') as file:
            raw = file.read(1025)
        if len(raw) > 1024:
            return None
        descriptor = json.loads(raw)
        port, token = descriptor['port'], descriptor['token']
        if (type(descriptor['version']) is not int or descriptor['version'] != 1 or
                type(port) is not int or not 1 <= port <= 65535 or
                not isinstance(token, str) or not re.fullmatch('[a-f0-9]{64}', token)):
            return None
        payload = {**fields, 'token': token}
        with socket.create_connection(('127.0.0.1', port), timeout=1) as sock:
            sock.sendall(json.dumps(payload, separators=(',', ':')).encode() + b'\n')
            with sock.makefile('rb') as file:
                line = file.readline(1025)
        if len(line) > 1024 or not line.endswith(b'\n'):
            return None
        return json.loads(line)
    except (OSError, ValueError, TypeError, KeyError, UnicodeError, RecursionError):
        return None


def read_settings(path=None):
    value = _exchange({'version': 1, 'op': 'settings'}, path)
    try:
        delay = value['animation']['delay_ms']
        mode = value['animation'].get('mode', 'animated')
        enabled = value['enabled']
        if (type(value['version']) is not int or value['version'] != 1 or value['running'] is not True or
                type(delay) is not int or not 0 <= delay <= 150 or mode not in ('animated', 'instant') or
                any(type(enabled[d]) is not bool for d in ('en_to_ru', 'ru_to_en'))):
            return None
        return {'version': 1, 'running': True, 'animation': {'delay_ms': delay, 'mode': mode},
                'enabled': {d: enabled[d] for d in ('en_to_ru', 'ru_to_en')}}
    except (TypeError, KeyError):
        return None


def _route_id(value):
    return isinstance(value, str) and re.fullmatch('[a-f0-9]{32}', value) is not None


def valid_route_request(request):
    if not isinstance(request, dict) or type(request.get('version')) is not int or request['version'] != 1:
        return False
    op = request.get('op')
    if op not in ('route_poll', 'route_guard', 'route_finish') or not _route_id(request.get('client')):
        return False
    fields = {'version', 'op', 'client'}
    if op != 'route_poll':
        fields.add('id')
        if not _route_id(request.get('id')):
            return False
    if op == 'route_finish':
        fields.add('result')
        if request.get('result') not in ('verified', 'stopped'):
            return False
    return set(request) == fields


def valid_route_reply(request, value):
    if not isinstance(value, dict) or type(value.get('version')) is not int or value['version'] != 1:
        return False
    status = value.get('status')
    op = request['op']
    if op == 'route_poll' and status == 'command':
        command = value.get('command')
        return (set(value) == {'version', 'status', 'command'} and isinstance(command, dict)
                and set(command) in ({'id', 'direction', 'delay_ms'}, {'id', 'direction', 'delay_ms', 'mode'})
                and command.get('mode', 'animated') in ('animated', 'instant') and _route_id(command['id'])
                and command['direction'] in ('en_to_ru', 'ru_to_en')
                and type(command['delay_ms']) is int and 0 <= command['delay_ms'] <= 150)
    statuses = {'route_poll': ('idle',), 'route_guard': ('allowed', 'cancelled'),
                'route_finish': ('finished', 'ignored')}
    return set(value) == {'version', 'status'} and status in statuses[op]


def request_route(request, path=None, *, browser_pid=None):
    """Forward only allowlisted operations; the browser never receives the IPC token."""
    if (not valid_route_request(request) or type(browser_pid) is not int
            or not 0 < browser_pid <= 0xffffffff):
        return None
    value = _exchange({**request, 'family': 'chromium', 'browser_pid': browser_pid}, path)
    return value if valid_route_reply(request, value) else None


def read_exact(stream, size):
    data = bytearray()
    while len(data) < size:
        chunk = stream.read(size - len(data))
        if not chunk:
            raise EOFError
        data.extend(chunk)
    return bytes(data)


def serve(source, destination, getter=read_settings, route_getter=request_route, binding_getter=None):
    """Read one bounded native frame. Return False at EOF or invalid framing."""
    try:
        size = struct.unpack('<I', read_exact(source, 4))[0]
        if not 0 < size <= MAX_FRAME:
            return False
        request = json.loads(read_exact(source, size))
        if (isinstance(request, dict) and set(request) == {'version', 'op'} and
                type(request['version']) is int and request['version'] == 1 and request['op'] == 'settings'):
            settings = getter()
            reply = {'version': 1, 'status': 'connected', 'settings': settings} if settings else {'version': 1, 'status': 'disconnected'}
            if binding_getter is not None:
                reply['browser_bound'] = bool(binding_getter())
        elif valid_route_request(request):
            reply = route_getter(request) or {'version': 1, 'status': 'unavailable'}
        else:
            reply = {'version': 1, 'status': 'invalid-request'}
        body = json.dumps(reply, separators=(',', ':')).encode('utf-8')
        destination.write(struct.pack('<I', len(body)) + body)
        destination.flush()
        return True
    except (EOFError, OSError, ValueError, UnicodeError, RecursionError):
        return False


if __name__ == '__main__':
    if os.name == 'nt':
        import msvcrt
        msvcrt.setmode(sys.stdin.fileno(), os.O_BINARY)
        msvcrt.setmode(sys.stdout.fileno(), os.O_BINARY)
    # The registered launcher runs this file with -I; import the sibling only.
    from importlib.util import spec_from_file_location, module_from_spec
    spec = spec_from_file_location('browser_peer', Path(__file__).with_name('browser_peer.py'))
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    with module.BrowserPeer() as peer:
        while serve(sys.stdin.buffer, sys.stdout.buffer,
                    route_getter=lambda request: request_route(request, browser_pid=peer.pid()),
                    binding_getter=lambda: peer.pid() is not None):
            pass
