# KeySwitcher

A local Windows 10/11 utility that converts selected text between English and Russian physical keyboard layouts. The current development build includes a desktop engine, settings window, tray icon, and optional VS Code and Chromium adapters using shared global hotkeys.

## Development setup

```cmd
python -m venv .venv
.venv\Scripts\activate.bat
python -m pip install -r requirements.txt
python gui.py
```

Click **Start**, select disposable text, and use the configured hotkey. Closing the settings window hides it in the tray. Use **Exit KeySwitcher** from the tray to stop both processes. For a console-free launch:

```cmd
start "" ".venv\Scripts\pythonw.exe" gui.pyw
```

| Default hotkey | Action |
| --- | --- |
| Ctrl + Shift + Backslash | English to Russian |
| Ctrl + Alt + Backslash | Russian to English |
| Ctrl + Shift + F11 | Stop engine |

The default Backslash virtual-key code is `0xE2`; other keyboards may require `0xDC` or another code. Stop the engine before recording or changing shortcuts. Close the GUI before manually changing `config/settings.json`, then restart it. Animation delay is 0–150 ms; 0 removes the artificial delay, not editor verification overhead.

## Supported editing routes

| Target | Route |
| --- | --- |
| Verified Notepad RichEditD2DPT control | UI Automation + Unicode input |
| Local VS Code file/untitled editor | Editor API via local IPC |
| Granted HTTP/HTTPS Chromium pages | Editor DOM via Native Messaging and local IPC |
| Verified native Chromium Omnibox | Experimental UI Automation route |

The adapters support one eligible selected range, not all editors or page types. Web input, search, URL and textarea fields and compatible top-frame contenteditable elements are supported. ChatGPT's observed ProseMirror configuration is covered by targeted regressions. New-tab Realbox, protected browser pages, iframe/shadow editors and unvalidated native editors are not supported. See [adapter setup](adapters/README.md) for permissions and connection setup.

Only characters that need conversion are replaced. Existing whitespace and unmapped characters are not retyped. The native path checks the focused element, text range, document context and caret; the adapters also check their editing context and route authorization. Native editing has conservative limits of 4096 UTF-16 units for a selection and 65536 for an exposed document, with a stricter 256-character Omnibox selection limit. These are implementation limits, not guarantees of provider capability.

`input_verified` reports verified native editor text and caret. `direct_unavailable` means that no validated direct path is available. `unsafe_selection` and `input_failed` indicate a stopped or unverified operation. Partial edits are possible; inspect the field before using editor Undo. Undo grouping is editor-dependent. No automatic retry or rollback is performed after a direct edit starts.

## Optional legacy clipboard path

The default is `"conversion": {"allow_clipboard_fallback": false}`. The current opt-in fallback is narrow: an eligible but unexposed `native-edit-context` outside recognized adapter routes. It is not a general compatibility mode for arbitrary applications. Adapter routing failures, protected fields, and failed direct edits never trigger clipboard fallback.

The legacy path retains snapshot, supported-format, conflict-detection and restoration checks. Clipboard restoration is not atomic; copy or paste may be delayed, and the original clipboard may not always be recoverable. Clipboard sequence numbers do not identify the source of every change. `success` here means submitted paste events, not verified editor text. Test this mode only on disposable data.

## Development and testing

- [TESTING.md](TESTING.md): Python, JavaScript, optional browser regressions and manual acceptance checklist.
- [IPC.md](IPC.md): loopback protocol and routing contract.
- [NATIVE_MESSAGING.md](NATIVE_MESSAGING.md): Windows browser bridge registration.
- `core/`: layout maps and pure conversion; `config/`: settings and validation.
- `services/`: conversion, routing, IPC and logging; `system/`: Windows integration.
- `integrations/`: Native Messaging bridge; `adapters/`: editor integrations.
- `tests/`, `browser_tests/`: automated tests; `tools/`: development and read-only diagnostic utilities.
- `gui.py`, `gui.pyw`: desktop interface; `main.py`: engine entry point.

## Privacy and limitations

Processing is local; no internet access is required by KeySwitcher. IPC uses loopback only and carries settings and routing metadata, not selected text. User text and clipboard contents are not intentionally logged. The input monitor counts interrupting events, not typed characters or pointer coordinates. Logs rotate under `logs/`. Website access is opt-in and may be broad if the user approves all HTTP/HTTPS sites. Permission does not guarantee that every field is eligible. Local IPC does not isolate against malicious software running under the same Windows account. The application cannot guarantee universal UIA compatibility, atomic edits or prevention of every race condition.

This is a development build, not a packaged release. Real Windows acceptance testing is required. Do not include test files, diagnostics, caches, personal settings or logs in release payloads.
