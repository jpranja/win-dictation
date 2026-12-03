"""Windows-only glue: global hotkey, clipboard, key typing. Not testable on a Mac."""
import sys
import time
import winreg

import win32api
import win32clipboard as wc
import win32event
import winerror
from pynput import keyboard

from core import make_combo


def key_name(k):
    if isinstance(k, keyboard.Key):
        return k.name  # e.g. "ctrl_r", "f9"
    c = getattr(k, "char", None)  # with Ctrl held pynput can give a control character: use the key code then
    vk = getattr(k, "vk", None)
    if not (c and c.isprintable()) and vk and (0x30 <= vk <= 0x39 or 0x41 <= vk <= 0x5A):
        c = chr(vk)  # Ctrl+K -> "k", not "vk75"
    if c == "+":
        return "plus"  # "+" separates keys in a combo setting
    return c.lower() if c and c.isprintable() else f"vk{k.vk}"


class Hotkeys:
    """Calls on_event(name, down). capture_next(cb): the keys held together are sent to cb as one combo
    string when the first of them is released (Esc first -> None)."""

    def __init__(self, on_event):
        self.on_event, self._capture, self._pressed, self._progress = on_event, None, [], None
        self._listener = keyboard.Listener(on_press=lambda k: self._fire(k, True),
                                           on_release=lambda k: self._fire(k, False))

    def start(self):
        self._listener.start()

    def stop(self):
        self._listener.stop()

    def capture_next(self, cb, progress=None):  # cb=None cancels; progress(keys) fires as keys go down
        self._capture, self._progress, self._pressed = cb, progress, []

    def _fire(self, k, down):
        name = key_name(k)
        if not self._capture:
            self.on_event(name, down)
        elif down:
            if name == "esc":  # Esc always cancels
                cb, self._capture = self._capture, None
                cb(None)
            elif name not in self._pressed and len(self._pressed) < 3:  # at most 3 keys
                self._pressed.append(name)
                if self._progress:
                    self._progress(make_combo(self._pressed))
        elif self._pressed:  # first release: the keys held so far are the combo
            cb, self._capture, keys, self._pressed = self._capture, None, self._pressed, []
            cb(make_combo(keys))


def _open():
    for _ in range(10):  # another app may briefly hold the clipboard
        try:
            wc.OpenClipboard()
            return
        except Exception:
            time.sleep(0.05)
    wc.OpenClipboard()


class WinClipboard:
    def __init__(self):
        self.kb = keyboard.Controller()

    def has_text(self):  # True for text or an empty clipboard
        _open()
        try:
            return wc.CountClipboardFormats() == 0 or bool(wc.IsClipboardFormatAvailable(wc.CF_UNICODETEXT))
        finally:
            wc.CloseClipboard()

    def get(self):
        _open()
        try:
            return wc.GetClipboardData(wc.CF_UNICODETEXT) if wc.IsClipboardFormatAvailable(wc.CF_UNICODETEXT) else ""
        finally:
            wc.CloseClipboard()

    def set(self, s):
        _open()
        try:
            wc.EmptyClipboard()
            wc.SetClipboardData(wc.CF_UNICODETEXT, s)
        finally:
            wc.CloseClipboard()

    def paste(self):
        with self.kb.pressed(keyboard.Key.ctrl):
            self.kb.tap("v")

    def type_text(self, s):
        self.kb.type(s)


_RUN = r"Software\Microsoft\Windows\CurrentVersion\Run"


def already_running():
    """True if another copy holds the named mutex (keeps the handle alive for this process)."""
    global _mutex
    _mutex = win32event.CreateMutex(None, False, "win-dictation-single-instance")
    return win32api.GetLastError() == winerror.ERROR_ALREADY_EXISTS


def autostart_get():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _RUN) as k:
            winreg.QueryValueEx(k, "win-dictation")
        return True
    except OSError:
        return False


def autostart_set(on):
    """Add or remove the per-user Run entry. Starts hidden in the tray (--tray). Raises OSError on failure."""
    if getattr(sys, "frozen", False):
        cmd = f'"{sys.executable}" --tray'
    else:
        import os

        cmd = f'"{sys.executable.replace("python.exe", "pythonw.exe")}" "{os.path.abspath(sys.argv[0])}" --tray'
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _RUN, 0, winreg.KEY_SET_VALUE) as k:
        if on:
            winreg.SetValueEx(k, "win-dictation", 0, winreg.REG_SZ, cmd)
        else:
            try:
                winreg.DeleteValue(k, "win-dictation")
            except FileNotFoundError:
                pass
