# KeySwitcher

A lightweight Windows utility for converting selected text
between keyboard layouts using physical key mappings.

## Project status

Under development. Functional console-based prototype
with configurable global hotkeys.

## Features

- English-to-Russian keyboard layout conversion.
- Russian-to-English keyboard layout conversion.
- Preservation of character case and line breaks.
- Configurable global hotkeys.
- Clipboard backup and restoration for supported formats.
- Clipboard access retries.
- Clipboard conflict detection.
- Detailed conversion results.
- Console and rotating file logging.
- Local JSON configuration.
- Automated tests.

## Supported layouts

- English (US)
- Russian

## Requirements

- Windows 10 or Windows 11
- Python
- Dependencies listed in requirements.txt

## Installation

Create a virtual environment:

    python -m venv .venv

Activate the virtual environment:

    .venv\Scripts\activate.bat

Install dependencies:

    python -m pip install -r requirements.txt

## Usage

Start the application:

    python main.py

Select text in another application and press the
corresponding global hotkey.

### Default hotkeys

| Hotkey | Action |
|--------|--------|
| Ctrl + Shift + Backslash | English to Russian |
| Ctrl + Alt + Backslash | Russian to English |
| Ctrl + Shift + F11 | Exit application |

The default Backslash virtual-key code is 0xE2.
Other keyboard configurations may require 0xDC
or another appropriate virtual-key code.

## Configuration

Application settings are stored in:

    config/settings.json

The configuration supports:

- Enabling and disabling conversion hotkeys.
- Changing virtual-key codes.
- Changing hotkey modifiers.
- Copy timeout.
- Paste delay.
- Key release timeout.
- Logging level.
- File logging.
- Log file size and backup count.

Changes require an application restart.

Missing configuration values are merged with defaults.

Invalid configuration files are preserved, and default
settings are used instead.

## Clipboard support

KeySwitcher attempts to preserve supported clipboard formats,
including Unicode text, HTML, RTF, selected Chromium formats,
and selected binary image formats.

Unsupported formats cause the conversion to be cancelled
before modifying the clipboard.

Clipboard sequence numbers are used to detect conflicting
changes and avoid overwriting newer clipboard contents.

## Logging

Log files are stored in:

    logs/keyswitcher.log

Log files are automatically rotated according to the
configured maximum file size and backup count.

Selected text and clipboard contents are not intentionally
included in application logs.

## Project structure

    KeySwitcher/
    ├── config/
    ├── core/
    ├── services/
    ├── system/
    ├── tests/
    ├── main.py
    └── requirements.txt

## Testing

Run all automated tests:

    python -m pytest -v

Automated tests use mocked Windows API functions
to avoid modifying the real clipboard or registering real global hotkeys.

Manual integration testing on Windows is still required.

## Known limitations

- Not all clipboard formats are supported.
- Complex OLE objects and file clipboard formats
  are not currently supported.
- Binary image and Chromium format support is experimental.
- Clipboard restoration is not fully atomic.
- Clipboard conflicts may prevent restoration
  of the original contents.
- Clipboard sequence numbers do not identify
  the source of every clipboard change.
- Paste completion cannot be universally verified.
- Virtual-key codes may differ between keyboards.
- Some applications may handle simulated keyboard input
  differently.
- The application currently requires a console window.

## Connection

KeySwitcher processes selected text locally.
No network connection is required.
