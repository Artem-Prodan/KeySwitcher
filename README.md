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

## Conversion modes (development stage)

Stop the engine before selecting **Instant conversion (supported editors)** in the settings window, then start it again. The default is Animated; `animation.mode` in the configuration is `animated` or `instant`. The shared mode is transmitted as metadata to connected adapters. Standalone adapters remain Animated.

Instant currently supports local VS Code editors, eligible native Win32 Edit controls (including verified rename fields and Run), and regular web `input`/`textarea` fields. It replaces the selected range once, ignores the animation delay, and verifies the result. No clipboard access or automatic retry is allowed. Instant also supports verified single-line UIA selections (up to 256 characters) in existing supported profiles, using one Unicode input batch, and contenteditable selections contained in one text node. UIA input is not atomic; document and caret are verified after the batch without automatic retry. Notepad (RichEditD2DPT) Instant first probes the focused plain-text native RichEdit control and cross-checks its document and selection against UI Automation. If supported, it uses undo-enabled EM_REPLACESEL once for a single-line selection, or verified changed spans for multiline text, preserving existing line endings. This experimental native path requires manual Windows verification. If the read-only probe cannot verify compatibility, the previously verified zero-delay character path is selected before editing; a failed native edit is never retried. Batched Unicode keyboard input remains disabled for Notepad. No clipboard access is used. Animated web input/textarea conversion uses native insertText for each character rather than setRangeText to preserve browser Undo history where supported. Undo grouping is editor-dependent: Animated or multiline span conversion may require multiple Ctrl+Z presses. Contenteditable already uses native insertText; site-specific Undo managers may behave differently. Telegram multiline Instant and cross-node or multiline contenteditable Instant use verified groups of consecutive changed characters, rather than animating each character. Telegram preflights exact UIA range boundaries and sends one Unicode batch per group; browser groups remain within individual text nodes. Existing line breaks, unchanged whitespace and DOM structure are preserved. No Enter events, clipboard fallback or automatic retry are used. These routes are not atomic and can still stop after a partially verified conversion; Undo behavior depends on the editor. Telegram span replacement requires manual Windows compatibility testing. Browser diagnostic tooltips distinguish selection, guard and other pre-write failures from post-edit verification failures, without reporting page content. Other UIA providers still reject multiline Instant selections. Discord Desktop now has an experimental plain-text navigation route (see below); Browser new-tab search has a narrowly scoped experimental native navigation route (see below). Update all adapters and restart all browsers when applying this development patch.

Optional real-browser tests: `python -m pytest browser_tests/test_instant_fields.py -q` after installing Playwright and its Chromium runtime. On an existing Chromium installation the `KEYSWITCHER_TEST_CHROMIUM` environment variable may specify the executable.

## Supported editing routes

| Target | Route |
| --- | --- |
| Verified Notepad RichEditD2DPT control | UI Automation + Unicode input (Animated only) |
| Local VS Code file/untitled editor | Editor API via local IPC |
| Granted HTTP/HTTPS Chromium pages | Editor DOM via Native Messaging and local IPC |
| Verified native Chromium Omnibox | Experimental UI Automation route |

The adapters support one eligible selected range, not all editors or page types. Web input, search, URL and textarea fields and compatible top-frame contenteditable elements are supported. ChatGPT's observed ProseMirror configuration is covered by targeted regressions. Protected browser pages, new-tab pages, iframe/shadow editors and unvalidated native editors are not supported by the DOM adapter. Recognized Chrome, Edge and CCleaner new-tab search fields are handled separately by the experimental Windows route. See [adapter setup](adapters/README.md) for permissions and connection setup.

In Animated mode, only characters that need conversion are replaced. Existing whitespace and unmapped characters are not retyped. The native path checks the focused element, text range, document context and caret; the adapters also check their editing context and route authorization. Native editing has conservative limits of 4096 UTF-16 units for a selection and 65536 for an exposed document, with a stricter 256-character Omnibox selection limit. These are implementation limits, not guarantees of provider capability.

`input_verified` reports verified native editor text and caret. `direct_unavailable` means that no validated direct path is available. `unsafe_selection` and `input_failed` indicate a stopped or unverified operation. Partial edits are possible; inspect the field before using editor Undo. Undo grouping is editor-dependent. No automatic retry or rollback is performed after a direct edit starts.

## Experimental Discord Desktop compatibility

The previous Slate UIA character-range route is not re-enabled. For a verified focused Slate Edit control in Discord, Discord PTB or Discord Canary, UIA reads the document, selection context and caret; bounded Left/Right and Shift+Right keyboard navigation obtains the next selection. A fresh exact prefix/selection/suffix check and foreground/input guard are required before each write. Only the route's own tagged synthetic keyboard events are excluded from the input-activity counter. The hook reads injection metadata, not typed characters or coordinates; external input still cancels the route. An active input monitor is required. No clipboard access, Enter, UIA Range.Select, or automatic retry is used.

Animated edits individual changed characters; Instant uses one Unicode batch for a single-line selection and consecutive changed spans for multiline text, without typing line breaks. The experimental limit is 256 selected characters from the supported EN/RU layouts, spaces and newlines. The Discord route also preserves UIA line/paragraph separators (LF, vertical tab, NEL, U+2028, U+2029) and non-breaking spaces exactly; these characters are never submitted as input. The verified navigation still has to acknowledge each boundary. A U+FEFF marker is accepted only adjacent to a recognized line boundary, kept verbatim in every document/selection check, and never typed. Navigation through such a gap uses single Right-key steps with observed forward progress; skipped virtual markers are allowed only within the exact verified gap, and overshoot or unacknowledged movement stops the operation. Other zero-width markers, in-word U+FEFF and object placeholders remain unsupported; rejection logs contain only fixed structural categories and counts, never text. Rich mentions, emoji-containing selections, other Unicode characters, complex formatting and unsupported fields are outside this first trial. UIA cannot verify all rich-text metadata, and injected Unicode batches are not atomic. A failed operation may leave a partial edit or changed selection. Test only disposable, unsent drafts; do not assume Undo grouping or delivery correctness until manually verified. `Discord navigation diagnostic` reports only stage, character index, counts and exception type.

Discord in supported Chromium browsers uses the existing DOM adapter, not this route. The automated Slate-like DOM fixture does not instantiate Discord's React/Slate application. Actual web composer, message editing and search fields require separate manual testing. No Discord client injection or third-party client modification is used.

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


## Experimental browser new-tab search compatibility

The native route recognizes Chrome (`chrome.exe`, focused editable ComboBox with AutomationId `input`, exact built-in Chrome new-tab document identity) and an experimental Edge profile (`msedge.exe`, focused editable Edit control, exact HTTPS MSN new-tab endpoint `/edge/ntp` on `ntp.msn.com` or `ntp.msn.cn`, no enclosing document) and CCleaner (`ccleanerbrowser.exe`, focused editable ComboBox, exact `chrome-extension://jfijboeaeajnoejbcdbhejlnmhepeige/index.html` origin and path, no enclosing document). Query and fragment do not determine document identity. It rechecks the field and document runtime identities, foreground/input state and ValuePattern/TextPattern agreement. It uses the verified keyboard-navigation algorithm already used for Discord, with an isolated Realbox reader; ordinary ComboBoxes remain unsupported. Animated converts individual changed characters; Instant submits the verified single-line selection once. Selections are limited to 256 plain EN/RU characters and spaces. No Enter, clipboard access, automatic retry or browser-script injection is used. Windows manual compatibility and Undo behavior still require confirmation. A failed operation may leave a partial edit. Chrome was manually verified. Edge and CCleaner still require Windows manual editing tests. The CCleaner profile is based on the observed read-only fixture; arbitrary extension pages remain unsupported. `python -m tools.debug_realbox` reports fixed document categories. On a disposable new tab only, `--show-location` reports sanitized document ancestor locations after verifying the known fixture, without query strings, fragments, credentials or field contents. Animated speed is limited by repeated UIA and navigation checks even at 0 ms; use Instant for faster edits.
