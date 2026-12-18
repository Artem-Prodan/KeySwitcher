# Chromium Native Messaging (development stage)

The extension requests only the existing read-only IPC settings. The native host reads the desktop endpoint locally, authenticates to loopback TCP and returns validated settings without exposing the token or any document data. If unavailable, the extension retains its standalone mode. This is not global hotkey routing.

## Windows setup

1. Apply the patch from the repository root. Reload the existing unpacked extension, version 0.0.7, and approve the new nativeMessaging permission if prompted.
2. Copy its 32-character ID from chrome://extensions (Developer mode).
3. In the activated project virtual environment run `python -m tools.register_native_host --browser chrome --extension-id YOUR_ID` (replace YOUR_ID). For Edge use `--browser edge` and its own ID. Multiple IDs for the same browser can be supplied with repeated `--extension-id` flags; registration replaces the allowlist for that browser.
4. Open Extension options and click Connection status. Start the Desktop engine and check again.
5. To undo registration run `python -m tools.register_native_host --browser chrome --unregister`. This removes the registry entry, not the generated files. The development launcher points to the current Python and project paths; re-register if they move. It requires ASCII paths and rejects shell expansion characters. No admin required under normal user policy. The final installer should register a packaged executable rather than the development CMD launcher.

## Tests

`python -m pytest -q`

`node --test adapters/vscode/conversion.test.js adapters/vscode/ipc.test.js adapters/chromium/native-settings.test.mjs`

Browser DOM regression tests remain separate: `python tools/test_contenteditable.py` (requires Playwright and its Chromium installation). The adapter still uses browser-local shortcuts scoped to Chrome and activeTab. No new site access permissions are added.
