# Editor adapters

Both adapters can use the Desktop global hotkeys through authenticated one-shot routing. They edit locally without clipboard access. Their editor-local commands remain available in standalone mode; do not bind them to the Desktop global combinations. Stop disables Desktop hotkeys, not separately invoked standalone commands.

## VS Code (development)

```cmd
code --new-window --extensionDevelopmentPath="%CD%\adapters\vscode"
```

The adapter activates automatically. Start Desktop and run **KeySwitcher: Connection Status** from the Command Palette. Select text in a disposable local or untitled text file, then use the Desktop hotkey. Remote editors, multiple selections, auxiliary Monaco controls and ambiguous contexts are not supported by the global route. Local commands use Desktop delay and direction settings while connected, otherwise their standalone delay.

## Chromium (development)

1. Open `chrome://extensions`, enable Developer mode, and choose Load unpacked. Select `adapters/chromium`.
2. Register the native bridge using [NATIVE_MESSAGING.md](../NATIVE_MESSAGING.md).
3. Open Extension options. Use Connection status to check the running Desktop engine.
4. For global hotkeys, grant access to selected websites or all HTTP/HTTPS websites. The all-sites grant is optional and provides broad browser permissions. Revoke a site or remove all website grants in the same options page.
5. Select text in an eligible field and use the Desktop hotkey. The extension icon tooltip reports verification or rejection. Separate browser shortcuts are optional; they may use temporary activeTab access and operate in standalone mode.

The DOM adapter supports top-frame text/search/URL inputs, textarea and compatible contenteditable. It does not edit passwords, protected/read-only fields, frames, shadow editors, browser chrome or internal new-tab pages. The native Omnibox is handled separately by Desktop. New-tab Realbox remains unsupported. Browser permissions do not bypass these constraints.

See [TESTING.md](../TESTING.md) for the local test page and acceptance checks.

## Mapping maintenance

After changing the canonical Python layouts, run `python -m tools.generate_adapter_layouts`. The Python tests verify both generated copies match the canonical tables. No Node packages are required for the adapters' current tests.
