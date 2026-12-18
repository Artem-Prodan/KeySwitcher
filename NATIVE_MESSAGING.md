# Chromium Native Messaging (development)

The browser starts a local bridge, which reads the Desktop endpoint and forwards only validated settings and routing requests over loopback. Native frames use a four-byte little-endian length and UTF-8 JSON. No user text or IPC token is returned to the browser. The global route uses a persistent native port; the settings request can use a separate short-lived connection.

## Windows registration

1. Load or reload `adapters/chromium` as an unpacked extension, and approve `nativeMessaging` if prompted.
2. Copy its 32-character ID from `chrome://extensions` (Developer mode).
3. In the activated project virtual environment run:

```cmd
python -m tools.register_native_host --browser chrome --extension-id YOUR_ID
```

Replace `YOUR_ID` with the actual extension ID. Use `--browser edge` or `--browser chromium` for those registry locations and their own extension IDs. Repeated `--extension-id` flags allow multiple IDs; registration replaces the allowlist for that browser. Normal per-user registration does not require admin access.

4. Start Desktop and check Connection status in Extension options. Grant website access as described in [adapters/README.md](adapters/README.md).

To unregister:

```cmd
python -m tools.register_native_host --browser chrome --unregister
```

This removes the matching registry entry, not the generated files. The development launcher points to the current Python and project paths; re-register if they move. It requires ASCII paths and rejects shell expansion characters. A release installer should register a packaged executable rather than the development CMD launcher. Registration on other Chromium-based browsers is not provided by the current script.
