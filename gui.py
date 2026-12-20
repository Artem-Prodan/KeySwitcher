"""Minimal settings window controlling a separate conversion engine process."""
import os
import subprocess
import sys
import tkinter as tk
from tkinter import ttk, messagebox
from pathlib import Path
from copy import deepcopy
from queue import Empty, Queue
from threading import Thread

import win32api

from system.tray import SystemTray
from system.hotkey_capture import capture_combination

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
        self.recording = False
        self.tray = None
        root.title("KeySwitcher")
        root.resizable(False, False)
        root.protocol("WM_DELETE_WINDOW", self.hide)
        panel = ttk.Frame(root, padding=20)
        panel.grid(sticky="nsew")
        ttk.Label(panel, text="KeySwitcher", font=("Segoe UI", 20)).grid(row=0, column=0, columnspan=7, sticky="w")
        self.status = tk.StringVar(value="Stopped")
        ttk.Label(panel, textvariable=self.status).grid(row=1, column=0, columnspan=7, sticky="w", pady=(4, 16))
        for col, label in enumerate(("Action", "Ctrl", "Shift", "Alt", "Win", "Key (VK)", "")):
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
            recorder = ttk.Button(panel, text="Record…", command=lambda a=action: self.record(a))
            recorder.grid(row=row, column=6, padx=4)
            self.editors.append(recorder)
        self.instant_mode = tk.BooleanVar(value=self.settings["animation"]["mode"] == "instant")
        mode_check = ttk.Checkbutton(panel, text="Instant conversion (supported editors)", variable=self.instant_mode)
        mode_check.grid(row=6, column=0, columnspan=7, sticky="w", pady=(8, 0))
        self.editors.append(mode_check)
        ttk.Label(panel, text="Stop the engine before editing. Use Record to capture a shortcut. Closing the window hides it in the tray.", wraplength=420).grid(row=7, column=0, columnspan=7, sticky="w", pady=12)
        buttons = ttk.Frame(panel)
        buttons.grid(row=8, column=0, columnspan=7, sticky="ew")
        self.save_button = ttk.Button(buttons, text="Save settings", command=self.save)
        self.save_button.pack(side="left", padx=(0, 8))
        self.start_button = ttk.Button(buttons, text="Start", command=self.start)
        self.start_button.pack(side="left", padx=(0, 8))
        self.stop_button = ttk.Button(buttons, text="Stop", command=self.stop, state="disabled")
        self.stop_button.pack(side="left")
        self.exit_button = ttk.Button(buttons, text="Exit", command=self.close)
        self.exit_button.pack(side="left", padx=(8, 0))
        try:
            self.tray = SystemTray(lambda action: self.events.put((None, action)), self.tray_state)
        except Exception as exc:
            messagebox.showwarning("System tray", f"Tray unavailable ({type(exc).__name__}). Closing will exit the application.", parent=root)
        self.root.after(100, self.poll)

    def tray_state(self):
        return (self.process is None and not self.closing and not self.recording,
                self.process is not None and not self.stopping and not self.closing)

    def show(self):
        if not self.closing:
            self.root.deiconify()
            self.root.lift()
            self.root.focus_force()

    def hide(self):
        if self.recording or self.closing:
            return
        if self.tray is not None and self.tray.visible:
            self.root.withdraw()
        else:
            self.close()

    def record(self, action):
        if self.process is not None or self.closing or self.recording:
            return
        self.recording = True
        dialog = tk.Toplevel(self.root)
        dialog.title("Record shortcut")
        dialog.transient(self.root)
        dialog.resizable(False, False)
        dialog.grab_set()
        selected = None
        prompt = tk.StringVar(value="Hold a modifier and press a key.")
        panel = ttk.Frame(dialog, padding=20)
        panel.pack(fill="both", expand=True)
        ttk.Label(panel, textvariable=prompt, wraplength=360).pack(pady=(0, 12))
        buttons = ttk.Frame(panel)
        buttons.pack()

        def finish():
            self.recording = False
            dialog.destroy()

        def apply():
            if selected is None:
                return
            modifiers, code = selected
            _, fields, key = self.fields[action]
            for name, var in fields.items():
                var.set(name in modifiers)
            key.set(code)
            finish()

        def on_key(event):
            nonlocal selected
            if self.closing:
                return "break"
            pressed = lambda vk: bool(win32api.GetKeyState(vk) & 0x8000)
            combo = capture_combination(event.keycode, pressed)
            if event.keysym == "Escape" and combo is None:
                finish()
                return "break"
            if combo is not None:
                selected = combo
                modifiers, code = combo
                prompt.set(" + ".join([name.title() for name in modifiers] + [f"{event.keysym} ({code})"]))
                apply_button.configure(state="normal")
            return "break"

        apply_button = ttk.Button(buttons, text="Use shortcut", command=apply, state="disabled")
        apply_button.pack(side="left", padx=(0, 8))
        ttk.Button(buttons, text="Cancel", command=finish).pack(side="left")
        dialog.protocol("WM_DELETE_WINDOW", finish)
        # Bind before widget/class bindings so Tab, Enter and Space are captured too.
        for widget in (dialog, panel, buttons, *buttons.winfo_children(), *panel.winfo_children()):
            widget.bind("<KeyPress>", on_key)
        dialog.focus_force()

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
            candidate["animation"]["mode"] = "instant" if self.instant_mode.get() else "animated"
            validate_settings(candidate)
            save_settings(candidate)
        except (ValueError, TypeError, KeyError, OSError) as exc:
            messagebox.showerror("Settings", str(exc), parent=self.root)
            return False
        self.settings = candidate
        self.status.set("Settings saved — stopped")
        return True

    def start(self):
        if self.process is not None or self.closing or self.recording or not self.save():
            return
        try:
            executable = Path(sys.executable)
            if executable.name.lower() == "pythonw.exe":
                executable = executable.with_name("python.exe")
            process = subprocess.Popen(
                [str(executable), "-u", str(ROOT / "main.py"), "--managed"],
                cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace",
                creationflags=subprocess.CREATE_NO_WINDOW,
                env={**os.environ, "PYTHONIOENCODING": "utf-8"},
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
                    elif sys.stdout is not None:
                        try:
                            print(line, end="", flush=True)
                        except (OSError, ValueError):
                            pass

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
            if process is None:
                if event == "open":
                    self.show()
                elif event == "start" and self.tray_state()[0]:
                    self.start()
                elif event == "stop" and self.tray_state()[1]:
                    self.stop()
                elif event == "exit":
                    self.close()
            elif process is self.process and event == "ready" and not self.stopping:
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
            try:
                if self.tray is not None:
                    self.tray.close()
            finally:
                self.root.destroy()
            return
        if self.tray is not None:
            self.tray.update_status(self.status.get())
            if not self.tray.visible and self.root.state() == "withdrawn":
                self.show()
        self.root.after(100, self.poll)

    def close(self):
        if self.recording:
            self.show()
            return
        self.closing = True
        self.start_button.configure(state="disabled")
        self.save_button.configure(state="disabled")
        self.stop()


def run():
    root = tk.Tk()
    SettingsWindow(root)
    root.mainloop()


if __name__ == "__main__":
    run()
