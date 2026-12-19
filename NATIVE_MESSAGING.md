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

## Multiple Chromium browsers

The same unpacked adapter is used by Chrome and Edge. Load `adapters/chromium`
in each browser separately, copy the actual extension ID in that browser, and
register the corresponding native host. In Edge, use `edge://extensions` and:

```cmd
python -m tools.register_native_host --browser edge --extension-id EDGE_ID
```

Website permissions belong to each browser profile and must be granted explicitly.
Connection status should report both `Desktop connected` and `Browser process verified`.
The host derives the browser PID from its actual Windows process ancestry, keeps a
handle to the live browser process, and forwards that PID only over authenticated
loopback. Browser JavaScript cannot provide the PID. The router compares it with
the PID captured at the hotkey, before claim, guard and finish. The existing focus,
tab and document checks remain active. Unidentified hosts cannot receive global
routing commands. This is cross-browser routing isolation, not a security boundary
against other malicious programs running as the same Windows user.

CCleaner Browser is an experimental compatibility target. If its extension loads,
first try the existing standard Chromium registration (`--browser chromium`) with
its actual extension ID. Its native-host registry lookup order is not verified.
If it does not find that host, testing the Chrome registration with both extension
IDs is possible; repeated `--extension-id` flags replace the whole allowlist, so
include every ID that should retain access. Do not edit unrelated registry entries
or disable browser security controls. A vendor-specific registration requires
confirmation of the actual registry location on Windows.

After this update reload each installed adapter and fully restart the browsers
(to discard old persistent native hosts). Restart Desktop as well. A connected
settings status by itself does not establish that global routes are available.
Test with two browsers open and selected text in both: only the foreground
browser may convert. Also verify cancellation when switching browsers mid-edit.
