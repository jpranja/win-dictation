"""Black pill hanging from the top edge of the screen, like Tenerife's (tkinter, Windows). Layout and numbers follow .pipeline/design.md.

All methods run on the Tk thread. It never takes focus and clicks pass through it.
"""
import ctypes
import math
import tkinter as tk
from ctypes import wintypes
from tkinter import font as tkfont

from core import dot_layout

FILL, INK, DIM, REC, KEY = "#000000", "#FFFFFF", "#6B6B6B", "#d33333", "#FF00FE"
ALPHA = 1.0
N_DOTS, GAP, SPEED = 28, 6, 36  # voice dots: how many, spacing (px at 100%), scroll speed (px per second, leftward)
R_MIN, R_MAX = 1.0, 2.6  # dot radius: silence .. loud (px at 100%)
GWL_EXSTYLE, NOACTIVATE, TOOLWINDOW, TRANSPARENT, TOPMOST = -20, 0x08000000, 0x80, 0x20, 0x8
ERR_HOLD_MS = 2500


def level_from_rms(rms):  # -50 dBFS = flat, -10 dBFS = full
    db = 20 * math.log10(max(rms, 1e-5))
    return min(1.0, max(0.0, (db + 50) / 40))


class _MONITORINFO(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT), ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD)]


def _work_area():
    """Full area of the screen the user is typing on: the focused window's, else the mouse pointer's."""
    try:
        u = ctypes.windll.user32
        u.GetForegroundWindow.restype = wintypes.HWND
        u.MonitorFromWindow.restype = u.MonitorFromPoint.restype = wintypes.HANDLE
        u.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
        u.MonitorFromPoint.argtypes = [wintypes.POINT, wintypes.DWORD]
        u.GetMonitorInfoW.argtypes = [wintypes.HANDLE, ctypes.POINTER(_MONITORINFO)]
        hwnd = u.GetForegroundWindow()
        if hwnd:
            mon = u.MonitorFromWindow(hwnd, 2)  # nearest
        else:
            pt = wintypes.POINT()
            u.GetCursorPos(ctypes.byref(pt))
            mon = u.MonitorFromPoint(pt, 2)
        mi = _MONITORINFO(ctypes.sizeof(_MONITORINFO))
        return mi.rcMonitor if mon and u.GetMonitorInfoW(mon, ctypes.byref(mi)) else None
    except Exception:
        return None  # caller falls back to the primary screen


class Pill:
    def __init__(self, root, get_rms):
        self.root, self.get_rms = root, get_rms
        self.s = root.winfo_fpixels("1i") / 96
        self.w, self.h = round(200 * self.s), round(34 * self.s)
        self.mode, self.level, self.fade_id, self.tick_id, self.err_id, self.alpha = None, 0.0, None, None, None, 0.0
        self.anim = True
        self.win = tk.Toplevel(root)
        self.win.withdraw()
        self.win.overrideredirect(True)
        self.win.attributes("-topmost", True, "-transparentcolor", KEY, "-alpha", 0.0)
        self.cv = tk.Canvas(self.win, bg=KEY, highlightthickness=0, bd=0)
        self.cv.pack(fill="both", expand=True)
        self.font = tkfont.Font(family="Segoe UI", size=9, weight="bold")
        self._styled = False
        self._no_focus()  # while still withdrawn, so the first show can never take focus

    # --- states -----------------------------------------------------------------------------
    def listening(self):
        self._enter("listen", self.w)
        self.hist = [0.0] * (N_DOTS + 1)  # one level per dot; new dots enter on the right and scroll left
        self.phase, self.tprev, self.level = 0.0, self.root.tk.call("clock", "milliseconds"), 0.0
        self.voice = [self.cv.create_oval(0, 0, 0, 0, fill=INK, outline=INK) for _ in self.hist]
        self._tick()

    def busy(self):  # dim dots stay still either side of the word
        self._enter("busy", self.w)
        s, cy = self.s, self.h // 2
        word = self.cv.create_text(self.w // 2, cy, text="Transcribing...", fill=INK, font=self.font)
        lo, hi = self.cv.bbox(word)[0] - 8 * s, self.cv.bbox(word)[2] + 8 * s
        r = R_MIN * s
        for i in range(N_DOTS):
            x = 16 * s + i * GAP * s
            if not lo < x < hi:
                self.cv.create_oval(x - r, cy - r, x + r, cy + r, fill=DIM, outline=DIM)

    def error(self, text):
        w = round((12 + 8 + 8) * self.s) + self.font.measure(text) + round(14 * self.s)
        self._enter("error", w)
        s, cy = self.s, self.h // 2
        self.cv.create_oval(round(12 * s), cy - round(4 * s), round(20 * s), cy + round(4 * s), outline=REC, width=2)
        self.cv.create_text(round(28 * s), cy, text=text, anchor="w", fill=INK, font=self.font)
        self.err_id = self.root.after(ERR_HOLD_MS, self.hide)

    def hide(self):
        self.mode = None
        self._cancel()
        if self.win.state() != "withdrawn":
            self._fade(0.0, 6)

    # --- internals --------------------------------------------------------------------------
    def _enter(self, mode, width):
        self._cancel()
        self.mode = mode
        self.cv.delete("all")
        self.anim = self._animations_on()
        self._place(width)
        h, r = self.h, round(11 * self.s)  # flat top flush with the screen edge, rounded bottom corners
        self.cv.create_rectangle(0, 0, width, h - r, fill=FILL, outline=FILL)
        self.cv.create_rectangle(r, 0, width - r, h, fill=FILL, outline=FILL)
        self.cv.create_oval(0, h - 2 * r, 2 * r, h, fill=FILL, outline=FILL)
        self.cv.create_oval(width - 2 * r, h - 2 * r, width, h, fill=FILL, outline=FILL)
        self.win.deiconify()
        self.win.attributes("-topmost", True)
        self._fade(ALPHA, 4)

    def _place(self, width):
        r = _work_area() or wintypes.RECT(0, 0, self.root.winfo_screenwidth(), 0)
        x, y = r.left + (r.right - r.left - width) // 2, r.top
        self.cv.config(width=width, height=self.h)
        self.win.geometry(f"{width}x{self.h}+{x}+{y}")

    def _no_focus(self):  # click-through, no taskbar button, never activated
        self.win.update_idletasks()
        u = ctypes.windll.user32
        hwnd = u.GetParent(self.win.winfo_id()) or self.win.winfo_id()
        u.SetWindowLongW(hwnd, GWL_EXSTYLE, u.GetWindowLongW(hwnd, GWL_EXSTYLE) | NOACTIVATE | TOOLWINDOW | TRANSPARENT | TOPMOST)
        self._styled = True

    def _animations_on(self):
        on = ctypes.c_int(1)  # SPI_GETCLIENTAREAANIMATION
        ctypes.windll.user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(on), 0)
        return bool(on.value)

    def _fade(self, target, steps):
        if self.fade_id:
            self.root.after_cancel(self.fade_id)
            self.fade_id = None
        if not self._animations_on():
            self._set_alpha(target)
            return
        step = (target - self.alpha) / steps

        def go(n):
            self._set_alpha(target if n == 0 else self.alpha + step)
            self.fade_id = self.root.after(30, go, n - 1) if n > 0 else None

        go(steps)

    def _set_alpha(self, a):
        self.alpha = max(0.0, min(ALPHA, a))
        self.win.attributes("-alpha", self.alpha)
        if self.alpha <= 0.0 and self.mode is None:
            self.win.withdraw()

    def _cancel(self):
        if self.err_id:
            self.root.after_cancel(self.err_id)
            self.err_id = None
        if self.tick_id:
            self.root.after_cancel(self.tick_id)
            self.tick_id = None

    def _tick(self):  # 30 fps, only while a moving state is on screen
        if self.mode == "listen":
            lv = level_from_rms(self.get_rms()) if self.anim else 0.5
            self.level = max(lv, self.level * 0.85)  # rise at once, fall slowly
            now = self.root.tk.call("clock", "milliseconds")
            s, gap = self.s, GAP * self.s
            if self.anim:  # Reduce Motion: dots stay still
                self.phase += SPEED * s * (now - self.tprev) / 1000
                while self.phase >= gap:
                    self.phase -= gap
                    self.hist = self.hist[1:] + [self.level]
            self.tprev = now
            self.hist[-1] = self.level  # the newest dot follows the voice live
            cy = self.h // 2
            for d, (x, r) in zip(self.voice, dot_layout(self.hist, self.phase, gap, 16 * s, R_MIN * s, R_MAX * s)):
                self.cv.coords(d, x - r, cy - r, x + r, cy + r)
        else:
            return
        self.tick_id = self.root.after(33, self._tick)
