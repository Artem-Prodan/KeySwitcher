# Editor-native adapters (experimental)

The desktop engine continues to support the manually verified Notepad UIA control. These separate, opt-in integrations use their host editor's own API, not the clipboard or simulated input. They do not synchronize settings with the desktop engine and do not yet share global shortcuts. Do not assign the same shortcut to both an adapter and the desktop engine.

## VS Code

From the project directory, with VS Code installed and its `code` command available:

```cmd
code --new-window --extensionDevelopmentPath="%CD%\adapters\vscode"
```

In the Extension Development Host open a disposable TXT file, select text, and execute **KeySwitcher: English to Russian** or **KeySwitcher: Russian to English** using the Command Palette. Optionally assign editor-local shortcuts using Keyboard Shortcuts. Only a single selected range in a file or untitled text document is accepted. Edits use `TextEditor.edit`, with explicit undo stops. No Node packages are required.

## Chromium

1. Open `chrome://extensions`, enable Developer mode, and choose Load unpacked. Select `adapters/chromium`.
2. In `chrome://extensions/shortcuts`, assign two distinct shortcuts that are not registered by the desktop engine.
3. Run `python -m http.server 8765 --bind 127.0.0.1 --directory tools` from the project directory, then open `http://127.0.0.1:8765/direct_test.html`.
4. Select text in the ordinary input or textarea, and trigger the assigned command. Inspect the field and the extension icon tooltip. Test the read-only and password fields: they must remain unchanged.
5. Stop the local test server with Ctrl+C. Disable or remove the unpacked extension when not testing it.

The adapter requests temporary active-tab access and scripting only. It supports ordinary text/search inputs and textarea in the main document; it does not support address bars, browser-internal pages, iframe/shadow editors, password fields, or contenteditable (including rich-text web editors). It dispatches synthetic input events; framework-controlled fields may reject or overwrite the change. Undo behavior is not guaranteed. Verify on disposable data before real use. No clipboard access, background page scanning, external requests or text logging are implemented.

## Mapping maintenance

After changing Python layout tables, run `python -m tools.generate_adapter_layouts` to regenerate the two local mapping files. The adapters are independent prototypes, not production release packages.
