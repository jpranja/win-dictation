"""win-dictation: tray app. Hold (or tap) a key, speak, text appears at the cursor. Windows only."""
import os
import threading
import time

from core import Controller, insert_text, load_settings, save_settings, split_at_pauses

SETTINGS = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "win-dictation", "settings.json")
LOG = os.path.join(os.path.dirname(SETTINGS), "log.txt")
COLORS = {"idle": "#888888", "rec": "#d33333", "busy": "#e9a100"}


def log(msg):
    print(msg, flush=True)
    try:
        os.makedirs(os.path.dirname(LOG), exist_ok=True)
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(time.strftime("%H:%M:%S ") + msg + "\n")
    except OSError:
        pass


def main():
    import traceback

    log("starting")
    try:
        _main()
    except Exception:
        log(traceback.format_exc())
        input("Crashed, see above. Press Enter to close.")


def _main():
    import pystray
    from PIL import Image, ImageDraw

    from audio import Recorder
    from engines import ParakeetEngine as Engine  # FermionEngine (Phonon) is swappable here
    from platform_win import Hotkeys, WinClipboard

    s = load_settings(SETTINGS)
    ctl = Controller(s.key, s.mode)
    rec, engine, clip, lock = Recorder(), Engine(), WinClipboard(), threading.Lock()
    state_lock = threading.RLock()  # tray thread and hotkey thread both drive ctl and rec
    pasting = threading.Event()  # our own Ctrl+V / typing must not trigger the hotkey

    def img(state):
        im = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
        ImageDraw.Draw(im).ellipse((8, 8, 56, 56), fill=COLORS[state])
        return im

    def look(state, tip=None):
        icon.icon = img(state)
        if tip:
            icon.title = tip[:127]  # Windows tooltip limit

    def run(act):
        if act:
            log(f"action: {act}")
        with state_lock:
            try:
                if act == "start":
                    rec.start()
                    look("rec", "win-dictation")
                elif act == "stop":
                    look("busy")
                    threading.Thread(target=work, args=(rec.stop(),), daemon=True).start()
                elif act == "cancel":
                    rec.stop()
                    look("idle")
            except Exception as e:  # never let an error escape into pynput's thread: it would stop the hook
                import traceback

                log("run failed: " + traceback.format_exc())
                ctl.abort()
                look("idle", f"No microphone: {e}")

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
            except Exception as e:
                log(f"transcribe/paste failed: {e!r}")
                look("idle", f"Engine not ready: {e}")
                if not engine.alive():
                    try:
                        engine.start()
                    except Exception:
                        pass
            else:
                if not ctl.recording:
                    look("idle", "win-dictation")

    def set_mode(mode):
        with state_lock:
            run(ctl.set_mode(mode))
        s.mode = mode
        save_settings(SETTINGS, s)

    def change_key():
        with state_lock:
            run(ctl.abort())
        look("idle", "Press the new key (Esc cancels)")

        def got(name):
            if name:
                with state_lock:
                    run(ctl.set_key(name))
                s.key = name
                save_settings(SETTINGS, s)
            look("idle", "win-dictation")

        hk.capture_next(got)

    def quit_():
        hk.stop()
        engine.stop()
        icon.stop()

    def boot(_):
        icon.visible = True
        look("busy", "Loading model (first run downloads it)...")
        log("loading model (first run downloads it, can take minutes)")
        try:
            engine.start()
            look("idle", "Ready")
            log("model ready, hold the key to dictate")
        except Exception as e:
            import traceback

            log("engine failed: " + traceback.format_exc())
            look("idle", f"Engine not ready: {e}")
        hk.start()

    def on_event(name, down):
        log(f"key {name} {'down' if down else 'up'}") if name == ctl.key or len(seen) < 8 and not seen.add(name) else None
        if pasting.is_set() and down:  # ignore our own injected presses; real releases still count
            return
        with state_lock:
            run(ctl.on_key(name, down, time.monotonic()))

    seen = set()  # log the first few distinct key names so a wrong key name is visible
    hk = Hotkeys(on_event)
    menu = pystray.Menu(
        pystray.MenuItem("Push-to-talk", lambda: set_mode("push"), checked=lambda _: ctl.mode == "push", radio=True),
        pystray.MenuItem("Toggle", lambda: set_mode("toggle"), checked=lambda _: ctl.mode == "toggle", radio=True),
        pystray.MenuItem("Change key...", change_key),
        pystray.MenuItem("Quit", quit_),
    )
    icon = pystray.Icon("win-dictation", img("busy"), "win-dictation", menu)
    icon.run(setup=boot)


if __name__ == "__main__":
    main()
