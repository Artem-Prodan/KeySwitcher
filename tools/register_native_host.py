"""Register the development Native Messaging host for the current Windows user."""
import argparse
import json
import os
import re
import sys
from pathlib import Path

HOST = 'com.keyswitcher.desktop'
KEYS = {'chrome': r'Software\Google\Chrome\NativeMessagingHosts',
        'edge': r'Software\Microsoft\Edge\NativeMessagingHosts',
        'chromium': r'Software\Chromium\NativeMessagingHosts'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--browser', choices=KEYS, default='chrome')
    parser.add_argument('--extension-id', action='append', default=[])
    parser.add_argument('--unregister', action='store_true')
    args = parser.parse_args()
    if os.name != 'nt':
        parser.error('Windows is required.')
    import winreg
    key_name = KEYS[args.browser] + '\\' + HOST
    folder = Path(os.environ['LOCALAPPDATA']) / 'KeySwitcher' / 'native-host' / args.browser
    manifest = folder / 'manifest.json'
    if args.unregister:
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_name) as key:
                existing, _ = winreg.QueryValueEx(key, '')
            if existing != str(manifest):
                parser.error('Registry entry belongs to another installation.')
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, key_name)
        except FileNotFoundError:
            pass
        print('Native host unregistered.')
        return
    if not args.extension_id or any(not re.fullmatch('[a-p]{32}', i) for i in args.extension_id):
        parser.error('Supply a valid 32-character extension ID from the browser.')
    root = Path(__file__).resolve().parents[1]
    script = root / 'integrations' / 'native_host.py'
    # cmd.exe expands percent signs even inside quotes. Reject unsafe paths.
    paths = [str(Path(sys.executable).resolve()), str(script)]
    if any(any(c in p for c in '%!\r\n"') for p in paths):
        parser.error('Unsupported characters in development launcher path.')
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_name) as key:
            existing, _ = winreg.QueryValueEx(key, '')
        if existing != str(manifest):
            parser.error('Registry entry belongs to another installation.')
    except FileNotFoundError:
        pass
    if any(c in str(folder) for c in '%!\r\n"'):
        parser.error('Unsupported characters in native host folder.')
    folder.mkdir(parents=True, exist_ok=True)
    launcher = folder / 'host.cmd'
    # UTF-8 paths can be unreliable with legacy cmd codepages; fail explicitly.
    try:
        command = ('@echo off\r\nsetlocal DisableDelayedExpansion\r\n"' + paths[0] + '" -I -u "' + paths[1] + '"\r\n').encode('ascii')
    except UnicodeEncodeError:
        parser.error('Development launcher requires ASCII project and Python paths.')
    launcher.write_bytes(command)
    manifest.write_text(json.dumps({'name': HOST, 'description': 'KeySwitcher local settings and routing bridge',
        'path': str(launcher), 'type': 'stdio',
        'allowed_origins': ['chrome-extension://' + i + '/' for i in sorted(set(args.extension_id))]}, indent=2), encoding='utf-8')
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, key_name) as key:
        winreg.SetValueEx(key, '', 0, winreg.REG_SZ, str(manifest))
    print('Native host registered for ' + args.browser + '.')
    print('Reload the extension and open Extension options.')


if __name__ == '__main__':
    main()
