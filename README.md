# KeySwitcher

A local Windows utility for converting selected text between English and Russian keyboard layouts using physical key mappings.

## Project status

Functional desktop prototype for Windows 10 and Windows 11 with configurable global hotkeys, a settings window, a notification-area icon and a background engine. Direct editing of Windows Notepad has been manually verified. Other UI Automation providers are read-only for diagnostics until editing support has been manually verified. Optional editor-native adapters are available separately.

## Installation and usage

Create and activate a virtual environment:

```cmd
python -m venv .venv
.venv\Scripts\activate.bat
python -m pip install -r requirements.txt
```

Start the settings window:

```cmd
python gui.py
```

Select **Start**, select disposable text in an editor, and use the configured hotkey. Closing the settings window hides it in the notification area; use **Exit KeySwitcher** from the tray to stop both processes.

For a console-free launch:

```cmd
start "" ".venv\Scripts\pythonw.exe" gui.pyw
```

### Default hotkeys

| Hotkey | Action |
| --- | --- |
| Ctrl + Shift + Backslash | English to Russian |
| Ctrl + Alt + Backslash | Russian to English |
| Ctrl + Shift + F11 | Stop engine |

The default Backslash virtual-key code is `0xE2`. Other keyboard configurations may require `0xDC` or another code. Stop the engine before recording or changing shortcuts in the settings window.

## Direct editing (default)

KeySwitcher uses the manually verified RichEditD2DPT focused control for native UI Automation editing. Other controls are not edited through UI Automation because read-only validation alone does not establish reliable input behavior.

- The focused text editor is preferred. For `native-edit-context`, the nearest same-process editable UIA ancestor may be inspected; page/document ancestors are not used as substitutes.
- Other providers may be inspected by the diagnostic tool, but are not edited by the desktop engine.
- Only characters that need conversion are replaced. Existing spaces, line breaks and unmapped characters are not retyped.
- The window, focused element, editable range and surrounding document text are checked before input. Each edit must be acknowledged through the document text and caret position before the next character is sent.
- The direct path does not read or modify clipboard contents. No clipboard fallback or automatic retry is performed after a direct editing attempt has started.

`input_verified` indicates that the provider reported the expected document and caret after the edits. `direct_unavailable` means a verified direct path is unavailable. `unsafe_selection` means an eligibility or consistency check failed. `input_failed` means the input could not be completed or verified; inspect the document before retrying. Partial edits are possible; automatic rollback is intentionally not attempted.

Direct editing requires a maximum selection of 4096 UTF-16 code units and an exposed document of at most 65536 UTF-16 code units. These limits are conservative, not claims about the underlying editor's capabilities. Rich text formatting, undo grouping, and provider-specific input behavior are not universally verified.

## Optional legacy clipboard compatibility

Settings are stored in `config/settings.json`. Missing values are merged with defaults; existing hotkeys and timing settings are preserved. By default:

```json
"conversion": {
    "allow_clipboard_fallback": false
}
```

This policy applies even to older configuration files that lack the new section. To opt in to the legacy clipboard path for the existing unexposed `native-edit-context` case, set `allow_clipboard_fallback` to `true` while the application is closed, then restart it. An explicit safety rejection or failed direct edit never falls back.

The legacy path retains its existing snapshot, supported-format, conflict-detection, and restoration mechanisms. Clipboard restoration is not atomic; copy or paste may be delayed, and the original clipboard may not always be recoverable. Clipboard sequence numbers do not identify the source of every change. `success` in this mode indicates submitted paste events, not verified editor text. Protected and unknown clipboard formats are not unconditionally accepted. Use only disposable data when testing this optional mode.

## Optional editor-native adapters

See `adapters/README.md` for separate VS Code and Chromium adapters. They use editor-local commands, not the desktop global hotkeys, and never access the clipboard. They are experimental, opt-in and not connected to the desktop GUI yet.

## Testing

```cmd
python -m pip install -r requirements-dev.txt
python -m pytest -q
```

Automated tests simulate Windows API operations and UI Automation providers. Real Windows integration testing is required.

For a read-only selection/range probe, stop the engine, enter `ghbdtn` in a disposable editor, run the following command and select the text within five seconds:

```cmd
python -m tools.debug_uia
```

The probe uses the production selection reader and reports whether the expected selection and character boundaries are exposed, without simulating input or accessing clipboard contents. A successful probe does not guarantee editing support.

For browser testing, open `tools/direct_test.html` locally. It contains ordinary input, textarea, contenteditable, read-only and disposable password fields, with no external resources or scripts.

## Project structure

- `core/`: layout maps and pure conversion logic
- `system/`: UI Automation, native input, clipboard/OLE, hotkeys and tray
- `services/`: conversion orchestration and logging
- `config/`: JSON settings and validation
- `tools/`: disposable manual test tools
- `tests/`: automated tests
- `gui.py`, `gui.pyw`: desktop interface and console-free launcher
- `main.py`: engine entry point

## Privacy and limitations

Processing is local; no network access is required. User text and clipboard contents are not intentionally logged. Logs are rotated in `logs/keyswitcher.log`. The direct mechanism does not bypass Windows access restrictions or protected input fields. Unsupported, read-only, ambiguous or changed text ranges must not be edited. UI Automation providers and injected input are not transactional; the application cannot guarantee universal compatibility or prevent all race conditions. Use the editor's undo facilities if a partial edit is reported, checking the document first.
