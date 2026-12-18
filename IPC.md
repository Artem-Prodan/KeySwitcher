# Local IPC — development stage 1

The Desktop engine exposes a read-only settings snapshot while running. The VS Code adapter requests it when a user invokes a conversion or Connection Status command. Desktop settings override the local delay and enabled directions while connected. The adapter uses its existing standalone settings if the engine is unavailable. Restart the Desktop GUI after manually editing its JSON configuration; the GUI caches settings and saves them on Start.

## Transport

A TCP server listens on an ephemeral port on 127.0.0.1 only. A per-engine-start 256-bit random token and port are published atomically in `%LOCALAPPDATA%/KeySwitcher/ipc-v1.json`. The token is not logged or committed. Clients use one bounded newline-delimited JSON request with version, token and op=settings. No document text, file paths, clipboard operations, remote editing commands or settings mutations are accepted. The service removes its own descriptor and closes its socket when the engine stops normally. A stale descriptor after abnormal termination is treated as disconnected if the server is unreachable and replaced on the next start.

This is a development transport for a single local Windows user and one engine instance. It relies on inherited permissions on the user's LocalAppData directory, not on isolation from malicious software running under the same account. Do not expose the port or share the descriptor. Production installation, cross-session instance ownership, authenticated command routing, Native Messaging and unified global hotkeys are later stages. No browser or editor code changes its clipboard access. No remote editor commands are supported by this service.

## Test

Run `python -m pytest -q` and `node --test adapters/vscode/conversion.test.js adapters/vscode/ipc.test.js` from the repository root. Start the engine through GUI. Open the VS Code Extension Development Host and invoke `KeySwitcher: Connection Status`. Verify that it reports the configured Desktop delay. Invoke conversion commands and check that the status bar reports Desktop mode. Stop the engine, check that status becomes disconnected, and verify standalone conversion. Exit the GUI before editing `config/settings.json` and reopen to apply a new delay. Verify both direction flags and clipboard preservation. The desktop global hotkeys are not yet forwarded to VS Code; use the existing extension commands.
