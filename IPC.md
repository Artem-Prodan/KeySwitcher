# Local IPC protocol (version 1)

Desktop hosts a TCP server on an ephemeral port on `127.0.0.1`. The per-engine 256-bit random token and port are published atomically in `%LOCALAPPDATA%\KeySwitcher\ipc-v1.json`. VS Code connects directly; the Chromium Native Messaging host forwards authenticated requests without exposing the token to the extension.

Each connection carries one bounded newline-delimited JSON request and response. The request includes `version: 1`, `token` and `op`. Requests are restricted to the following operations:

| Operation | Additional request fields | Result |
| --- | --- | --- |
| `settings` | None | Running state, animation delay and enabled directions |
| `route_poll` | `family`, `client` | Idle or a single command (`id`, `direction`, `delay_ms`) |
| `route_guard` | `family`, `client`, `id` | Allowed or cancelled |
| `route_finish` | `family`, `client`, `id`, `result` | Finished or ignored |

Families are `vscode` and `chromium`. Client and ticket IDs are 32 lowercase hexadecimal characters. Finish results are `verified` or `stopped`. No user text, clipboard payloads, settings writes or arbitrary execution commands are accepted.

Unclaimed tickets expire after 2 seconds. A claimed ticket is owned by one client and has a renewable 4-second lease. Focus/interrupting-input changes cancel the route; guards and editor-local checks are required before edits. An uncertain or expired route never triggers clipboard fallback. The server removes its own descriptor and closes on normal shutdown; clients treat unreachable stale descriptors as disconnected. Desktop global hotkeys stop when the engine stops, but explicitly invoked standalone adapter commands retain their existing behavior.

This transport is intended for a single local Windows account and engine. It relies on inherited permissions on the user's LocalAppData directory and is not a security boundary against malicious software running under that same account. Do not expose the port or share the descriptor. For tests see [TESTING.md](TESTING.md).
