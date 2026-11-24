"""Speech engines. Both: transcribe(x) -> str for a 16 kHz mono float32 numpy array."""
import io
import os
import socket
import subprocess
import sys
import time
import wave

import numpy as np
import requests

from core import SR


def to_wav(x):
    pcm = (np.clip(x, -1, 1) * 32767).astype("<i2")
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())
    return buf.getvalue()


class FermionEngine:
    """Phonon-2.5 through Fermion's own local server (stays warm between key presses)."""

    def __init__(self, model="phonon-2.5-en", port=8010):
        self.model, self.port, self.proc = model, port, None

    def start(self):
        self.stop()
        try:
            socket.create_connection(("127.0.0.1", self.port), 0.5).close()
            raise RuntimeError(f"port {self.port} already in use (old server still running?)")
        except OSError:
            pass
        cmd = ["fermion", "serve", self.model, "--port", str(self.port)]
        help_ = subprocess.run(cmd + ["--help"], capture_output=True, encoding="utf-8", errors="replace", timeout=20).stdout
        if "--host" in help_:
            cmd += ["--host", "127.0.0.1"]
        self.proc = subprocess.Popen(
            cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        deadline = time.time() + 180  # first run downloads the model
        while True:
            if self.proc.poll() is not None:
                raise RuntimeError("fermion serve exited")
            try:
                socket.create_connection(("127.0.0.1", self.port), 1).close()
                break
            except OSError:
                if time.time() > deadline:
                    self.stop()
                    raise TimeoutError("fermion serve did not start in 180 s")
                time.sleep(0.5)
        self._require_loopback()

    def _require_loopback(self):
        import psutil

        for c in psutil.net_connections(kind="tcp"):
            if c.status == "LISTEN" and c.laddr.port == self.port and c.laddr.ip not in ("127.0.0.1", "::1"):
                self.stop()
                raise RuntimeError(f"engine listens on {c.laddr.ip}, not loopback: refusing to run")

    def alive(self):
        return self.proc is not None and self.proc.poll() is None

    def transcribe(self, x):
        r = requests.post(
            f"http://127.0.0.1:{self.port}/v1/audio/transcriptions",
            files={"file": ("clip.wav", to_wav(x), "audio/wav")},
            data={"model": self.model},
            timeout=30,
        )
        r.raise_for_status()
        return r.json()["text"].strip()

    def stop(self):
        if self.alive():
            if getattr(subprocess, "CREATE_NO_WINDOW", 0):  # Windows: kill the launcher's child tree too
                subprocess.run(["taskkill", "/F", "/T", "/PID", str(self.proc.pid)], capture_output=True)
            else:
                self.proc.terminate()
        self.proc = None


def model_dir():
    """Folder holding the bundled model files next to the exe (or the repo), else None."""
    base = os.path.dirname(sys.executable) if getattr(sys, "frozen", False) else os.path.dirname(os.path.abspath(__file__))
    d = os.path.join(base, "model")
    return d if os.path.exists(os.path.join(d, "vocab.txt")) else None


class ParakeetEngine:
    """Baseline: NVIDIA Parakeet TDT 0.6B v3, int8 ONNX on CPU, in-process."""

    def start(self):
        import onnx_asr

        local = model_dir()
        if local:  # bundled copy: load from disk, never touch the network
            os.environ["HF_HUB_OFFLINE"] = "1"
        self.m = onnx_asr.load_model("nemo-parakeet-tdt-0.6b-v3", local, quantization="int8")

    def alive(self):
        return hasattr(self, "m")

    def transcribe(self, x):
        return self.m.recognize(x.astype(np.float32), sample_rate=SR).strip()

    def stop(self):
        pass
