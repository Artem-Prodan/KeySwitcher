"""Read-only Chromium Native Messaging bridge to the existing desktop IPC."""
import json
import os
import re
import socket
import struct
import sys
from pathlib import Path

HOST_NAME = 'com.keyswitcher.desktop'
MAX_FRAME = 4096


def read_settings(path=None):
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
        with socket.create_connection(('127.0.0.1', port), timeout=1) as sock:
            sock.sendall(json.dumps({'version': 1, 'token': token, 'op': 'settings'}).encode() + b'\n')
            with sock.makefile('rb') as file:
                line = file.readline(1025)
        if len(line) > 1024 or not line.endswith(b'\n'):
            return None
        value = json.loads(line)
        delay = value['animation']['delay_ms']
        enabled = value['enabled']
        if (type(value['version']) is not int or value['version'] != 1 or value['running'] is not True or
                type(delay) is not int or not 0 <= delay <= 150 or
                any(type(enabled[d]) is not bool for d in ('en_to_ru', 'ru_to_en'))):
            return None
        return {'version': 1, 'running': True, 'animation': {'delay_ms': delay},
                'enabled': {d: enabled[d] for d in ('en_to_ru', 'ru_to_en')}}
    except (OSError, ValueError, TypeError, KeyError, UnicodeError, RecursionError):
        return None


def read_exact(stream, size):
    data = bytearray()
    while len(data) < size:
        chunk = stream.read(size - len(data))
        if not chunk:
            raise EOFError
        data.extend(chunk)
    return bytes(data)


def serve(source, destination, getter=read_settings):
    # One request per invocation (runtime.sendNativeMessage).
    try:
        size = struct.unpack('<I', read_exact(source, 4))[0]
        if not 0 < size <= MAX_FRAME:
            return
        request = json.loads(read_exact(source, size))
        if (not isinstance(request, dict) or set(request) != {'version', 'op'} or
                type(request['version']) is not int or request['version'] != 1 or request['op'] != 'settings'):
            reply = {'version': 1, 'status': 'invalid-request'}
        else:
            settings = getter()
            reply = {'version': 1, 'status': 'connected', 'settings': settings} if settings else {'version': 1, 'status': 'disconnected'}
        body = json.dumps(reply, separators=(',', ':')).encode('utf-8')
        destination.write(struct.pack('<I', len(body)) + body)
        destination.flush()
    except (EOFError, OSError, ValueError, UnicodeError, RecursionError):
        return


if __name__ == '__main__':
    if os.name == 'nt':
        import msvcrt
        msvcrt.setmode(sys.stdin.fileno(), os.O_BINARY)
        msvcrt.setmode(sys.stdout.fileno(), os.O_BINARY)
    serve(sys.stdin.buffer, sys.stdout.buffer)
