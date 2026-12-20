"""Authenticated loopback settings and one-shot adapter routing. No text payloads."""
import hmac
import json
import os
import secrets
import socketserver
import tempfile
import threading
import time
from pathlib import Path
from contextlib import nullcontext
from services.conversion_router import valid_route_request


PROTOCOL = 1
MAX_REQUEST = 512


def endpoint_path():
    return Path(os.environ["LOCALAPPDATA"]) / "KeySwitcher" / "ipc-v1.json"


class _Handler(socketserver.BaseRequestHandler):
    def handle(self):
        deadline = time.monotonic() + 1.0
        data = bytearray()
        try:
            while b"\n" not in data:
                remaining = deadline - time.monotonic()
                if remaining <= 0 or len(data) >= MAX_REQUEST:
                    return
                self.request.settimeout(remaining)
                chunk = self.request.recv(MAX_REQUEST - len(data))
                if not chunk:
                    return
                data.extend(chunk)
            line, trailing = data.split(b"\n", 1)
            if trailing:
                return
            request = json.loads(line.decode("utf-8"))
            if not isinstance(request, dict) or not {"version", "token", "op"} <= set(request):
                return
            token = request["token"]
            if not isinstance(token, str) or not token.isascii() or not hmac.compare_digest(token, self.server.token):
                return
            if type(request["version"]) is not int or request["version"] != PROTOCOL:
                return
            if request["op"] == "settings" and set(request) == {"version", "token", "op"}:
                payload = self.server.payload
            elif self.server.router is not None and valid_route_request(request, authenticated=True):
                payload = self.server.router.handle(request)
            else:
                return
            self.request.settimeout(0.5)
            self.request.sendall((json.dumps(payload, separators=(",", ":")) + "\n").encode("utf-8"))
        except (OSError, ValueError, UnicodeError, RecursionError):
            # Never log request bodies, tokens, or arbitrary local client data.
            return


class _Server(socketserver.TCPServer):
    def service_actions(self):
        if self.router is not None:
            self.router.busy()  # Expire unused tickets even if no adapter is connected.


class LocalIPC:
    def __init__(self, settings, path=None, router=None, worker_context=nullcontext):
        self.router = router
        self.worker_context = worker_context
        self.path = Path(path) if path is not None else endpoint_path()
        self.payload = {
            "version": PROTOCOL,
            "running": True,
            "animation": {"delay_ms": settings["animation"]["delay_ms"],
                          "mode": settings["animation"].get("mode", "animated")},
            "enabled": {direction: settings["hotkeys"][direction]["enabled"]
                        for direction in ("en_to_ru", "ru_to_en")},
        }
        self.server = None
        self.thread = None
        self.descriptor = None

    def start(self):
        if self.server is not None:
            raise RuntimeError("IPC already started.")
        server = _Server(("127.0.0.1", 0), _Handler)
        server.token = secrets.token_hex(32)
        server.payload = self.payload
        server.router = self.router
        self.descriptor = {"version": PROTOCOL, "port": server.server_address[1], "token": server.token}
        temporary = None
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=self.path.parent,
                                             prefix="ipc-", suffix=".tmp", delete=False) as file:
                temporary = Path(file.name)
                json.dump(self.descriptor, file)
            os.replace(temporary, self.path)
            self.server = server
            def worker():
                with self.worker_context():
                    server.serve_forever(poll_interval=0.1)
            self.thread = threading.Thread(target=worker, daemon=True)
            self.thread.start()
        except BaseException:
            server.server_close()
            self.server = None
            self.thread = None
            self._remove_descriptor()
            raise
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)
        return self

    def _remove_descriptor(self):
        try:
            if json.loads(self.path.read_text(encoding="utf-8")) == self.descriptor:
                self.path.unlink(missing_ok=True)
        except (OSError, ValueError, UnicodeError):
            pass

    def close(self):
        if self.server is None:
            return
        if self.router is not None:
            self.router.close()
        self._remove_descriptor()
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()
        self.server = None
        self.thread = None
