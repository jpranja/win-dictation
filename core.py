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


_MOD = re.compile(r"(ctrl|alt|shift|cmd)(_[lr])?")
_MOD_ORDER = ("ctrl", "alt", "shift", "cmd")


def _norm(name):  # in a combo, left and right modifiers are the same key: ctrl_l -> ctrl
    m = _MOD.fullmatch(name)
    return m[1] if m else name


def make_combo(names):
    """Keys held together -> setting string 'ctrl+space'. One key stays as it is (ctrl_r keeps its side)."""
    names = list(dict.fromkeys(names))
    if len(names) == 1:
        return names[0]
    names = list(dict.fromkeys(_norm(n) for n in names))
    mods = sorted((n for n in names if n in _MOD_ORDER), key=_MOD_ORDER.index)
    return "+".join(mods + [n for n in names if n not in _MOD_ORDER])


def _parts(key):
    return [p for p in key.split("+") if p] or [key]  # a lone "+" key is a key, not a separator


class Controller:
    """Turns key down/up events into "start" | "stop" | "cancel" | None. key = one name or 'a+b' combo."""

    def __init__(self, key, mode):
        if mode not in MODES:
            raise ValueError(f"unknown mode {mode!r}")
        self.mode = mode
        self._set(key)
        self.recording = False
        self._t0 = 0.0

    def _set(self, key):
        self.key = key
        self._keys = frozenset(_parts(key))
        self._multi = len(self._keys) > 1
        self._down = set()  # combo keys currently held

    def on_key(self, key, down, now):
        if self._multi:
            key = _norm(key)
        if key not in self._keys:
            return None
        was = self._down == self._keys
        self._down.add(key) if down else self._down.discard(key)
        active = self._down == self._keys
        if self.mode == "push":
            if active and not was and not self.recording:
                return self._begin(now)
            if not active and self.recording:  # a repeated down while still active is auto-repeat
                return self._end(now)
            return None
        if active and not was:  # toggle: each time the whole combo goes down
            return self._end(now) if self.recording else self._begin(now)
        return None

    def abort(self):
        self._down.clear()  # a key-up may have been swallowed while capturing or changing mode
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
        self._set(key)
        return act

    def _begin(self, now):
        self.recording, self._t0 = True, now
        return "start"

    def _end(self, now):
        self.recording = False
        return "stop" if now - self._t0 >= MIN_HOLD_S else "cancel"


def dot_layout(hist, phase, gap, x0, rmin, rmax):
    """Scrolling voice dots. hist = levels 0..1, oldest first. Returns [(x, radius)]: louder = bigger, the left end shrinks to nothing."""
    out = []
    for i, lv in enumerate(hist):
        x = x0 + i * gap - phase
        out.append((x, (rmin + (rmax - rmin) * lv) * min(1.0, max(0.0, (x - x0) / gap))))
    return out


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
    if "+" in name and len(name) > 1 and name.strip("+"):
        return " + ".join(key_label(p) for p in _parts(name))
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
