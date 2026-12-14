"""Native Windows notification-area icon owned by the GUI thread."""
from uuid import uuid4

import win32api
import win32con
import win32gui


class SystemTray:
    CALLBACK = win32con.WM_USER + 20
    OPEN, START, STOP, EXIT = 101, 102, 103, 104

    def __init__(self, post_action, get_state):
        self.post_action = post_action
        self.get_state = get_state
        self.hwnd = None
        self.visible = False
        self.closed = False
        self.tooltip = "KeySwitcher — Stopped"
        self.instance = win32api.GetModuleHandle(None)
        self.class_name = "KeySwitcherTray_" + uuid4().hex
        self.taskbar_created = win32gui.RegisterWindowMessage("TaskbarCreated")
        self.icon = win32gui.LoadIcon(0, win32con.IDI_APPLICATION)
        wc = win32gui.WNDCLASS()
        wc.hInstance = self.instance
        wc.lpszClassName = self.class_name
        wc.lpfnWndProc = {
            self.CALLBACK: self.on_notify,
            self.taskbar_created: self.on_taskbar_created,
            win32con.WM_COMMAND: self.on_command,
        }
        win32gui.RegisterClass(wc)
        try:
            self.hwnd = win32gui.CreateWindow(
                self.class_name, "KeySwitcher tray", win32con.WS_OVERLAPPED,
                0, 0, 0, 0, 0, 0, self.instance, None,
            )
            self.add_icon()
        except Exception:
            self.close()
            raise

    def icon_data(self):
        return (self.hwnd, 0,
                win32gui.NIF_ICON | win32gui.NIF_MESSAGE | win32gui.NIF_TIP,
                self.CALLBACK, self.icon, self.tooltip[:127])

    def add_icon(self):
        win32gui.Shell_NotifyIcon(win32gui.NIM_ADD, self.icon_data())
        self.visible = True

    def update_status(self, status):
        tooltip = "KeySwitcher — " + status
        if self.visible and tooltip == self.tooltip:
            return
        self.tooltip = tooltip
        try:
            if self.visible:
                win32gui.Shell_NotifyIcon(win32gui.NIM_MODIFY, self.icon_data())
            elif not self.closed:
                self.add_icon()
        except Exception:
            self.visible = False

    def on_taskbar_created(self, hwnd, msg, wparam, lparam):
        self.visible = False
        if not self.closed:
            try:
                self.add_icon()
            except Exception:
                pass  # The GUI retries and remains accessible on failure.
        return 0

    def on_command(self, hwnd, msg, wparam, lparam):
        action = {self.OPEN: "open", self.START: "start",
                  self.STOP: "stop", self.EXIT: "exit"}.get(wparam & 0xFFFF)
        if action:
            self.post_action(action)
        return 0

    def on_notify(self, hwnd, msg, wparam, lparam):
        if lparam == win32con.WM_LBUTTONDBLCLK:
            self.post_action("open")
        elif lparam == win32con.WM_RBUTTONUP:
            self.show_menu()
        return 0

    def show_menu(self):
        menu = win32gui.CreatePopupMenu()
        try:
            can_start, can_stop = self.get_state()
            win32gui.AppendMenu(menu, win32con.MF_STRING, self.OPEN, "Open settings")
            win32gui.AppendMenu(menu, win32con.MF_SEPARATOR, 0, "")
            for command, label, enabled in ((self.START, "Start engine", can_start),
                                             (self.STOP, "Stop engine", can_stop)):
                flags = win32con.MF_STRING | (0 if enabled else win32con.MF_GRAYED)
                win32gui.AppendMenu(menu, flags, command, label)
            win32gui.AppendMenu(menu, win32con.MF_SEPARATOR, 0, "")
            win32gui.AppendMenu(menu, win32con.MF_STRING, self.EXIT, "Exit KeySwitcher")
            x, y = win32gui.GetCursorPos()
            try:
                win32gui.SetForegroundWindow(self.hwnd)
            except Exception:
                pass  # Windows may refuse foreground activation.
            win32gui.TrackPopupMenu(menu, win32con.TPM_LEFTALIGN | win32con.TPM_RIGHTBUTTON,
                                    x, y, 0, self.hwnd, None)
            win32gui.PostMessage(self.hwnd, win32con.WM_NULL, 0, 0)
        finally:
            win32gui.DestroyMenu(menu)

    def close(self):
        if self.closed:
            return
        self.closed = True
        if self.hwnd:
            try:
                win32gui.Shell_NotifyIcon(win32gui.NIM_DELETE, (self.hwnd, 0))
            except Exception:
                pass
            win32gui.DestroyWindow(self.hwnd)
            self.hwnd = None
        self.visible = False
        win32gui.UnregisterClass(self.class_name, self.instance)
