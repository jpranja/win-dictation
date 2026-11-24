"""Windows-only glue: global hotkey, clipboard, key typing. Not testable on a Mac."""
import time

import win32clipboard as wc
from pynput import keyboard


def key_name(k):
    if isinstance(k, keyboard.Key):
        return k.name  # e.g. "ctrl_r", "f9"
    return k.char.lower() if getattr(k, "char", None) else f"vk{k.vk}"


class Hotkeys:
    """Calls on_event(name, down). capture_next(cb) sends the next key press to cb instead (Esc -> None)."""

    def __init__(self, on_event):
        self.on_event, self._capture = on_event, None
        self._listener = keyboard.Listener(on_press=lambda k: self._fire(k, True),
                                           on_release=lambda k: self._fire(k, False))

    def start(self):
        self._listener.start()

    def stop(self):
        self._listener.stop()

    def capture_next(self, cb):
        self._capture = cb

    def _fire(self, k, down):
        name = key_name(k)
        if self._capture and down:
            cb, self._capture = self._capture, None
            cb(None if name == "esc" else name)
        elif not self._capture:
            self.on_event(name, down)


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
