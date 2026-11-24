"""Pure logic for win-dictation. Imports only stdlib + numpy, so it tests anywhere."""
import json
import os
import re
import tempfile
import time
from dataclasses import asdict, dataclass

import numpy as np

SR = 16000
MIN_HOLD_S = 0.3
MAX_CLIP_S = 30.0
MODES = ("push", "toggle")


@dataclass
class Settings:
    key: str = "ctrl_r"
    mode: str = "push"


def load_settings(path):
    s = Settings()
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
        if isinstance(d.get("key"), str) and d["key"]:
            s.key = d["key"]
        if d.get("mode") in MODES:
            s.mode = d["mode"]
    except (OSError, ValueError, AttributeError):
        pass  # missing, corrupt or odd-shaped file: keep defaults
    return s


def save_settings(path, s):
    d = os.path.dirname(path) or "."
    os.makedirs(d, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=d, suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(asdict(s), f)
    os.replace(tmp, path)  # atomic: never a half-written settings file


class Controller:
    """Turns key down/up events into "start" | "stop" | "cancel" | None."""

    def __init__(self, key, mode):
        if mode not in MODES:
            raise ValueError(f"unknown mode {mode!r}")
        self.key, self.mode = key, mode
        self.recording = False
        self._held = False  # toggle mode: key still down since the last press (auto-repeat)
        self._t0 = 0.0

    def on_key(self, key, down, now):
        if key != self.key:
            return None
        if self.mode == "push":
            if down and not self.recording:
                return self._begin(now)
            if not down and self.recording:  # a down while recording is key auto-repeat
                return self._end(now)
            return None
        if not down:
            self._held = False
        elif not self._held:
            self._held = True
            return self._end(now) if self.recording else self._begin(now)
        return None

    def abort(self):
        was, self.recording = self.recording, False
        return "cancel" if was else None

    def set_mode(self, mode):
        if mode not in MODES:
            raise ValueError(f"unknown mode {mode!r}")
        act = self.abort()
        self.mode = mode
        return act

    def set_key(self, key):
        act = self.abort()
        self.key = key
        return act

    def _begin(self, now):
        self.recording, self._t0 = True, now
        return "start"

    def _end(self, now):
        self.recording = False
        return "stop" if now - self._t0 >= MIN_HOLD_S else "cancel"


def split_at_pauses(x, sr=SR, max_s=MAX_CLIP_S):
    """Cut a long clip at the quietest 0.2 s window in the last 5 s before each max_s point."""
    max_n, win, look = int(max_s * sr), int(0.2 * sr), int(5 * sr)
    out = []
    while len(x) > max_n:
        lo = max(0, max_n - look)
        c = np.concatenate(([0.0], np.cumsum(x[lo:max_n].astype(np.float64) ** 2)))
        i = int(np.argmin(c[win:] - c[:-win]))
        cut = lo + i + win // 2
        out.append(x[:cut])
        x = x[cut:]
    out.append(x)
    return out


def insert_text(text, clip, wait=0.15):
    """clip: has_text(), get(), set(s), paste(), type_text(s). Never loses a non-text clipboard."""
    if not text.strip():
        return
    if not clip.has_text():  # image or files on the clipboard: type instead of overwriting
        clip.type_text(text)
        return
    saved = clip.get()  # shortcut: restores plain text only, rich formats are lost; upgrade if it bites
    try:
        clip.set(text)
        clip.paste()
        time.sleep(wait)
    finally:
        clip.set(saved)


_KEYS = {"alt_gr": "AltGr", "caps_lock": "Caps Lock", "scroll_lock": "Scroll Lock", "num_lock": "Num Lock",
         "print_screen": "Print Screen", "page_up": "Page Up", "page_down": "Page Down", "cmd": "Win", "cmd_r": "Right Win"}


def key_label(name):
    """pynput key name -> text for people: ctrl_r -> 'Right Ctrl', vk226 -> 'Key 226'."""
    if name in _KEYS:
        return _KEYS[name]
    if m := re.fullmatch(r"vk(\d+)", name):
        return f"Key {m[1]}"
    side = ""
    if name.endswith(("_r", "_l")):
        side, name = ("Right " if name[-2:] == "_r" else "Left "), name[:-2]
    return side + (name.upper() if re.fullmatch(r"f\d+", name) else name.replace("_", " ").title())


def status_text(state, key, mode, detail=""):
    """state: loading | ready | rec | busy | error. Text is cut to two lines of the window's status band."""
    k = key_label(key)
    push = mode == "push"
    t = {
        "loading": "Loading speech model...",
        "ready": f"Ready. Hold {k} to talk." if push else f"Ready. Tap {k} to start.",
        "rec": "Listening..." if push else f"Listening... tap {k} to stop.",
        "busy": "Transcribing...",
        "error": detail or "Something went wrong. Details are in log.txt.",
    }[state]
    return t if len(t) <= 80 else t[:77].rstrip() + "..."
