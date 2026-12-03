"""Settings window (tkinter, Windows). Layout and colours follow .pipeline/design.md.

All methods must run on the Tk thread; other threads go through root.after(0, ...).
"""
import ctypes
import tkinter as tk
from ctypes import wintypes
from tkinter import ttk

from core import key_label

BG, BAND, TXT, MUTED = "#FFFFFF", "#F3F3F3", "#1A1A1A", "#5F5F5F"
DOT = {"ready": "#888888", "loading": "#e9a100", "busy": "#e9a100", "rec": "#d33333", "error": "#d33333"}
FONT = ("Segoe UI", 10)


class Window:
    """cb: on_mode(mode), on_capture(), on_cancel_capture(), on_autostart(bool)."""

    def __init__(self, root, key, mode, autostart, cb):
        self.root, self.cb, self.capturing = root, cb, False
        root.title("win-dictation")
        root.configure(bg=BG)
        root.attributes("-toolwindow", True)  # slim title bar, close button only, no taskbar button
        root.protocol("WM_DELETE_WINDOW", self.hide)
        root.bind("<Escape>", lambda e: self.cb["on_cancel_capture"]() if self.capturing else self.hide())

        st = ttk.Style()
        try:
            st.theme_use("vista")
        except tk.TclError:
            pass
        for w in ("TLabel", "TRadiobutton", "TCheckbutton", "TFrame"):
            st.configure(w, background=BG, foreground=TXT, font=FONT)
        st.configure("TButton", font=FONT)
        st.configure("Muted.TLabel", foreground=MUTED)
        st.configure("Tip.TLabel", foreground=MUTED, font=("Segoe UI", 9))
        st.configure("Hint.TLabel", foreground=MUTED, font=("Segoe UI", 10, "italic"))

        band = tk.Frame(root, bg=BAND, height=44)
        band.pack(fill="x")
        band.pack_propagate(False)
        self.dot = tk.Canvas(band, width=10, height=10, bg=BAND, highlightthickness=0)
        self.dot.pack(side="left", padx=(16, 8))
        self.status = tk.Label(band, bg=BAND, fg=TXT, font=("Segoe UI Semibold", 10), anchor="w",
                               justify="left", wraplength=314)
        self.status.pack(side="left", fill="both", expand=True)

        body = ttk.Frame(root, padding=(16, 16, 16, 16))
        body.pack(fill="both")
        ttk.Label(body, text="Key", style="Muted.TLabel", width=7).grid(row=0, column=0, sticky="w")
        self.key = ttk.Label(body, text=key_label(key))
        self.key.grid(row=0, column=1, sticky="w")
        self.btn = ttk.Button(body, text="Change key", underline=0, width=11, command=self._toggle_capture)
        self.btn.grid(row=0, column=2, sticky="e")

        ttk.Label(body, text="Tip: combos like Ctrl + Win do nothing on their own.", style="Tip.TLabel").grid(
            row=1, column=1, columnspan=2, sticky="w", pady=(2, 0))
        self.mode = tk.StringVar(value=mode)
        ttk.Label(body, text="Mode", style="Muted.TLabel").grid(row=2, column=0, sticky="w", pady=(8, 0))
        self.radios = {}
        for i, (v, t) in enumerate((("push", "Hold to talk"), ("toggle", "Tap to toggle"))):
            r = ttk.Radiobutton(body, text=t, value=v, variable=self.mode, command=lambda: cb["on_mode"](self.mode.get()))
            r.grid(row=2 + i, column=1, columnspan=2, sticky="w", pady=(8 if i == 0 else 0, 0))
            self.radios[v] = r

        self.auto = tk.BooleanVar(value=autostart)
        self.chk = ttk.Checkbutton(body, text="Start with Windows", underline=11, variable=self.auto,
                                   command=lambda: cb["on_autostart"](self.auto.get()))
        self.chk.grid(row=4, column=0, columnspan=3, sticky="w", pady=(8, 0))
        root.bind("<Alt-c>", lambda e: self.btn.invoke())
        root.bind("<Alt-w>", lambda e: self.chk.invoke())

        root.update_idletasks()
        scale = root.winfo_fpixels("1i") / 96
        w, h = max(int(320 * scale), root.winfo_reqwidth()), root.winfo_reqheight()
        x, y = self._corner(w, h, int(12 * scale))
        root.geometry(f"{w}x{h}+{x}+{y}")
        root.resizable(False, False)
        self.radios[mode].focus_set()
        self.set_status("loading", "Loading speech model...")

    def _corner(self, w, h, gap):  # bottom-right of the work area, above the taskbar
        r = wintypes.RECT()
        if ctypes.windll.user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(r), 0):
            return r.right - w - gap, r.bottom - h - gap
        return self.root.winfo_screenwidth() - w - gap, self.root.winfo_screenheight() - h - 60

    def set_status(self, state, text):
        self.dot.delete("all")
        c = DOT[state]
        if state == "error":
            self.dot.create_oval(1, 1, 9, 9, outline=c, width=2)  # ring: differs from recording by shape
        else:
            self.dot.create_oval(0, 0, 10, 10, fill=c, outline=c)
        self.status.config(text=text)

    def set_key(self, key):
        self.key.config(text=key_label(key))

    def set_mode(self, mode):
        self.mode.set(mode)

    def set_capturing(self, on, key):
        self.capturing = on
        self.key.config(text="Press a key or combination..." if on else key_label(key), style="Hint.TLabel" if on else "TLabel")
        self.btn.config(text="Cancel" if on else "Change key", underline=-1 if on else 0)

    def show_held(self, combo):  # live label while keys are held during capture
        if self.capturing:
            self.key.config(text=key_label(combo) + (" + ..." if len(combo.split("+")) < 3 else ""))

    def _toggle_capture(self):
        self.cb["on_cancel_capture"]() if self.capturing else self.cb["on_capture"]()

    def show(self):
        self.root.deiconify()
        self.root.lift()
        self.root.focus_force()

    def hide(self):
        self.root.withdraw()
