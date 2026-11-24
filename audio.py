"""Microphone capture: 16 kHz mono float32, opened per key press so the mic is off when idle."""
import numpy as np

from core import SR


class Recorder:
    def __init__(self):
        self._chunks, self._stream = [], None

    def start(self):
        import sounddevice as sd

        self._chunks = []
        self._stream = sd.InputStream(
            samplerate=SR, channels=1, dtype="float32",
            callback=lambda data, frames, t, status: self._chunks.append(data.copy()),
        )
        self._stream.start()

    def stop(self):
        if self._stream:
            self._stream.stop()
            self._stream.close()
            self._stream = None
        return np.concatenate(self._chunks)[:, 0] if self._chunks else np.zeros(0, np.float32)
