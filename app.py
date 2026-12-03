"""win-dictation: hold (or tap) a key, speak, text appears at the cursor. Windows only.

Threads: the main thread runs the Tk settings window; pystray runs detached; pynput has its own
hook thread. Other threads reach Tk only through post() (a queue the Tk thread polls); never call Tk from them.
"""
import ctypes
import os
import queue
import sys
import threading
import time
import traceback

from core import Controller, insert_text, load_settings, save_settings, split_at_pauses, status_text

SETTINGS = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "win-dictation", "settings.json")
LOG = os.path.join(os.path.dirname(SETTINGS), "log.txt")
COLORS = {"ready": "#888888", "loading": "#e9a100", "busy": "#e9a100", "rec": "#d33333", "error": "#d33333"}
MIC_ERR = "No microphone found. Plug one in or check Windows sound settings."
ENGINE_ERR = "Speech model didn't load. Restart the app; details are in log.txt."


def log(msg):
    print(msg, flush=True)  # harmless without a console
    try:
        os.makedirs(os.path.dirname(LOG), exist_ok=True)
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(time.strftime("%H:%M:%S ") + msg + "\n")
    except OSError:
        pass


def main():
    log("starting")
    try:
        _main()
    except Exception:
        log(traceback.format_exc())
        try:
            from tkinter import messagebox

            messagebox.showerror("win-dictation", "The app crashed. Details are in:\n" + LOG)
        except Exception:
            pass


def _main():
    import tkinter as tk

    import pystray
    from PIL import Image, ImageDraw

    from audio import Recorder
    from engines import ParakeetEngine as Engine  # FermionEngine (Phonon) is swappable here
    from platform_win import Hotkeys, WinClipboard, already_running, autostart_get, autostart_set
    from overlay import Pill
    from ui import Window

    if already_running():
        log("already running, exiting")
        return
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)  # sharp text at 125-150% scaling
    except Exception:
        pass

    s = load_settings(SETTINGS)
    ctl = Controller(s.key, s.mode)
    rec, engine, clip, lock = Recorder(), Engine(), WinClipboard(), threading.Lock()
    state_lock = threading.RLock()  # tray, window and hotkey threads all drive ctl and rec
    pasting = threading.Event()  # our own Ctrl+V / typing must not trigger the hotkey
    cur = {"state": "loading", "ready": False}
    seen = set()
    ui_q, key_q = queue.SimpleQueue(), queue.SimpleQueue()

    def post(f, *a):  # any thread -> Tk thread, never blocks (root.after from another thread can deadlock)
        ui_q.put((f, a))

    root = tk.Tk()

    def pump():
        while not ui_q.empty():
            f, a = ui_q.get()
            try:
                f(*a)
            except Exception:
                log("ui call failed: " + traceback.format_exc())
        root.after(50, pump)

    win = Window(root, s.key, s.mode, autostart_get(), {
        "on_mode": lambda m: apply_mode(m),
        "on_capture": lambda: start_capture(),
        "on_cancel_capture": lambda: end_capture(None),
        "on_autostart": lambda on: apply_autostart(on),
    })
    if "--tray" in sys.argv:
        win.hide()
    pill = Pill(root, lambda: rec.level)

    def img(state):
        im = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
        ImageDraw.Draw(im).ellipse((8, 8, 56, 56), fill=COLORS[state])
        return im

    def look(state, detail="", short=""):  # any thread: the one place that sets status text, tray, window, pill
        cur["state"] = state
        text = status_text(state, ctl.key, ctl.mode, detail)
        icon.icon = img(state)
        icon.title = text[:127]  # Windows tooltip limit
        if detail:
            log(f"status {state}: {detail}")
        post(win.set_status, state, text)
        if state == "rec":
            post(pill.listening)
        elif state == "busy":
            post(pill.busy)
        elif state == "error" and short:
            post(pill.error, short)
        elif state == "ready":
            post(pill.hide)

    def run(act):
        if act:
            log(f"action: {act}")
        with state_lock:
            try:
                if act == "start":
                    rec.start()
                    look("rec")
                elif act == "stop":
                    look("busy")
                    threading.Thread(target=work, args=(rec.stop(),), daemon=True).start()
                elif act == "cancel":
                    rec.stop()
                    look("ready")
            except Exception:  # never let an error escape into pynput's thread: it would stop the hook
                log("run failed: " + traceback.format_exc())
                ctl.abort()
                look("error", MIC_ERR, "No microphone")

    def work(x):
        with lock:  # one clip at a time so pasted text keeps its order
            try:
                log(f"audio: {len(x) / 16000:.1f} s, peak {abs(x).max() if len(x) else 0:.3f}")
                t0 = time.perf_counter()
                text = " ".join(t for t in (engine.transcribe(p) for p in split_at_pauses(x)) if t)
                log(f"text ({time.perf_counter() - t0:.2f} s): {text!r}")
                pasting.set()
                try:
                    insert_text(text, clip)
                finally:
                    time.sleep(0.1)  # let the injected key-ups arrive before listening again
                    pasting.clear()
            except Exception:
                log("transcribe/paste failed: " + traceback.format_exc())
                if not ctl.recording:  # a newer clip is being recorded: keep its indicator
                    look("error", "Transcription failed. Details are in log.txt.", "Couldn't transcribe")
            else:
                if not ctl.recording:
                    look("ready")

    def refresh():  # key or mode changed: sync window and tray, reword the Ready text
        win.set_key(ctl.key)
        win.set_mode(ctl.mode)
        icon.update_menu()
        if cur["state"] in ("ready", "rec"):
            look(cur["state"])

    def apply_mode(mode):  # Tk thread (tray calls arrive via post)
        with state_lock:
            run(ctl.set_mode(mode))
        s.mode = mode
        save_settings(SETTINGS, s)
        refresh()

    def start_capture():  # Tk thread
        with state_lock:
            run(ctl.abort())
        win.set_capturing(True, ctl.key)
        win.show()
        # short delay so the Space/Enter that activated the button is not taken as the new key
        root.after(300, lambda: hk.capture_next(end_capture, lambda c: post(win.show_held, c)) if win.capturing else None)

    def end_capture(name):  # name None = cancelled; may arrive on the pynput thread
        def done():
            hk.capture_next(None)
            if name:
                with state_lock:
                    run(ctl.set_key(name))
                s.key = name
                save_settings(SETTINGS, s)
            win.set_capturing(False, ctl.key)
            refresh()

        post(done)

    def apply_autostart(on):  # Tk thread
        try:
            autostart_set(on)
        except OSError as e:
            log(f"autostart failed: {e!r}")
            win.auto.set(not on)
            look("error", "Couldn't turn on Start with Windows. Try running once as your normal user.")

    def quit_():
        hk.stop()
        engine.stop()
        icon.stop()
        root.destroy()

    def boot():
        log("loading model (bundled, no download)")
        try:
            engine.start()
        except Exception:
            log("engine failed: " + traceback.format_exc())
            look("error", ENGINE_ERR, "Speech model not loaded")
            return
        cur["ready"] = True
        look("ready")
        log("model ready")

    def key_worker():  # hook callbacks only enqueue: Windows drops a hook that blocks ~300 ms (mic open)
        while True:
            name, down, t = key_q.get()
            try:
                with state_lock:
                    run(ctl.on_key(name, down, t))
            except Exception:
                log("key worker failed: " + traceback.format_exc())

    def on_event(name, down):
        if name not in seen and len(seen) < 64:  # distinct key names: a wrong key name shows in the log
            seen.add(name)
            log(f"key seen: {name}")
        if not cur["ready"] or (pasting.is_set() and down):  # model not loaded, or our own injected press
            return
        key_q.put((name, down, time.monotonic()))

    hk = Hotkeys(on_event)
    tray = lambda f: (lambda *_: post(f))  # tray callbacks arrive on pystray's thread
    menu = pystray.Menu(
        pystray.MenuItem("Settings", tray(win.show), default=True),
        pystray.MenuItem("Push-to-talk", tray(lambda: apply_mode("push")), checked=lambda _: ctl.mode == "push", radio=True),
        pystray.MenuItem("Toggle", tray(lambda: apply_mode("toggle")), checked=lambda _: ctl.mode == "toggle", radio=True),
        pystray.MenuItem("Change key...", tray(start_capture)),
        pystray.MenuItem("Quit", tray(quit_)),
    )
    icon = pystray.Icon("win-dictation", img("loading"), "win-dictation", menu)
    icon.run_detached()
    hk.start()  # started now so "Change key" works while the model loads; dictation waits for ready
    threading.Thread(target=key_worker, daemon=True).start()
    threading.Thread(target=boot, daemon=True).start()
    pump()
    root.mainloop()


if __name__ == "__main__":
    main()
