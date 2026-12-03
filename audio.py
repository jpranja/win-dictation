"""Microphone capture: 16 kHz mono float32, opened per key press so the mic is off when idle."""
import numpy as np

from core import SR


class Recorder:
    def __init__(self):
        self._chunks, self._stream = [], None
        self.level = 0.0  # RMS loudness of the latest chunk, for the on-screen indicator

    def start(self):
        import sounddevice as sd

        self._chunks = []
        self._stream = sd.InputStream(
            samplerate=SR, channels=1, dtype="float32",
            callback=self._on_audio,
        )
        self._stream.start()

    def _on_audio(self, data, frames, t, status):
        self._chunks.append(data.copy())
        self.level = float(np.sqrt(np.mean(data ** 2)))  # RMS; the pill maps it to bars

    def stop(self):
        if self._stream:
            self._stream.stop()
            self._stream.close()
            self._stream = None
        self.level = 0.0
        return np.concatenate(self._chunks)[:, 0] if self._chunks else np.zeros(0, np.float32)
