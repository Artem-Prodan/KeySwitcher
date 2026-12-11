"""Minimal settings window controlling a separate conversion engine process."""
import subprocess
import sys
import tkinter as tk
from tkinter import ttk, messagebox
from pathlib import Path
from copy import deepcopy
from queue import Empty, Queue
from threading import Thread

from config.settings import load_settings, save_settings, validate_settings

ROOT = Path(__file__).resolve().parent
ACTIONS = (("en_to_ru", "English → Russian"),
           ("ru_to_en", "Russian → English"), ("exit", "Stop engine"))
MODIFIERS = ("ctrl", "shift", "alt", "win")


class SettingsWindow:
    def __init__(self, root):
        self.root = root
        self.settings = load_settings()
        self.process = None
        self.events = Queue()
        self.closing = False
        self.stopping = False
        root.title("KeySwitcher")
        root.resizable(False, False)
        root.protocol("WM_DELETE_WINDOW", self.close)
        panel = ttk.Frame(root, padding=20)
        panel.grid(sticky="nsew")
        ttk.Label(panel, text="KeySwitcher", font=("Segoe UI", 20)).grid(row=0, column=0, columnspan=6, sticky="w")
        self.status = tk.StringVar(value="Stopped")
        ttk.Label(panel, textvariable=self.status).grid(row=1, column=0, columnspan=6, sticky="w", pady=(4, 16))
        for col, label in enumerate(("Action", "Ctrl", "Shift", "Alt", "Win", "Key (VK)")):
            ttk.Label(panel, text=label).grid(row=2, column=col, padx=4, sticky="w")
        self.fields = {}
        self.editors = []
        for row, (action, label) in enumerate(ACTIONS, 3):
            hotkey = self.settings["hotkeys"][action]
            enabled = tk.BooleanVar(value=hotkey["enabled"])
            check = ttk.Checkbutton(panel, text=label, variable=enabled)
            check.grid(row=row, column=0, sticky="w", pady=5)
            if action == "exit":
                check.state(["disabled"])
            else:
                self.editors.append(check)
            mods = {}
            for col, name in enumerate(MODIFIERS, 1):
                var = tk.BooleanVar(value=name in hotkey["modifiers"])
                widget = ttk.Checkbutton(panel, variable=var)
                widget.grid(row=row, column=col)
                self.editors.append(widget)
                mods[name] = var
            key = tk.StringVar(value=hotkey["key"])
            entry = ttk.Entry(panel, textvariable=key, width=9)
            entry.grid(row=row, column=5, padx=4)
            self.editors.append(entry)
            self.fields[action] = enabled, mods, key
        ttk.Label(panel, text="Stop the engine before editing. Example: 0xE2 or 0xDC for Backslash.", wraplength=420).grid(row=6, column=0, columnspan=6, sticky="w", pady=12)
        buttons = ttk.Frame(panel)
        buttons.grid(row=7, column=0, columnspan=6, sticky="ew")
        self.save_button = ttk.Button(buttons, text="Save settings", command=self.save)
        self.save_button.pack(side="left", padx=(0, 8))
        self.start_button = ttk.Button(buttons, text="Start", command=self.start)
        self.start_button.pack(side="left", padx=(0, 8))
        self.stop_button = ttk.Button(buttons, text="Stop", command=self.stop, state="disabled")
        self.stop_button.pack(side="left")
        self.root.after(100, self.poll)

    def set_running(self, running):
        for widget in self.editors + [self.save_button, self.start_button]:
            widget.configure(state="disabled" if running else "normal")
        self.stop_button.configure(state="normal" if running else "disabled")

    def save(self):
        if self.process is not None:
            return False
        candidate = deepcopy(self.settings)
        try:
            for action, (enabled, mods, key) in self.fields.items():
                candidate["hotkeys"][action].update(
                    enabled=enabled.get(),
                    modifiers=[name for name, var in mods.items() if var.get()],
                    key=key.get().strip(),
                )
            validate_settings(candidate)
            save_settings(candidate)
        except (ValueError, TypeError, KeyError, OSError) as exc:
            messagebox.showerror("Settings", str(exc), parent=self.root)
            return False
        self.settings = candidate
        self.status.set("Settings saved — stopped")
        return True

    def start(self):
        if self.process is not None or not self.save():
            return
        try:
            process = subprocess.Popen(
                [sys.executable, "-u", str(ROOT / "main.py"), "--managed"],
                cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=None, text=True, encoding="utf-8", errors="replace",
            )
        except OSError as exc:
            messagebox.showerror("Start failed", str(exc), parent=self.root)
            return
        self.process = process
        self.stopping = False
        self.status.set("Starting…")
        self.set_running(True)

        def read_output():
            with process.stdout as stream:
                for line in stream:
                    if line.strip() == "KEYSWITCHER_READY":
                        self.events.put((process, "ready"))

        Thread(target=read_output, daemon=True).start()

    def stop(self):
        if self.process is None or self.stopping:
            return
        self.stopping = True
        self.status.set("Stopping — finishing current operation…")
        self.stop_button.configure(state="disabled")
        try:
            self.process.stdin.close()
        except OSError:
            pass

    def poll(self):
        while True:
            try:
                process, event = self.events.get_nowait()
            except Empty:
                break
            if process is self.process and event == "ready" and not self.stopping:
                self.status.set("Running")
        if self.process is not None:
            code = self.process.poll()
            if code is not None:
                try:
                    self.process.stdin.close()
                except OSError:
                    pass
                self.process = None
                self.stopping = False
                self.set_running(False)
                self.status.set("Stopped" if code == 0 else f"Engine failed ({code}) — see console/log")
        if self.closing and self.process is None:
            self.root.destroy()
            return
        self.root.after(100, self.poll)

    def close(self):
        self.closing = True
        self.start_button.configure(state="disabled")
        self.save_button.configure(state="disabled")
        self.stop()


if __name__ == "__main__":
    root = tk.Tk()
    SettingsWindow(root)
    root.mainloop()
