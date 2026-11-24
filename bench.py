"""Compare engines on your own recordings: python bench.py a.wav b.wav [--engines fermion,parakeet]

WAVs must be 16 kHz mono 16-bit (convert: ffmpeg -i in.wav -ar 16000 -ac 1 out.wav).
RTF = latency / audio length (lower is faster; 0.01 = 100x real time).
"""
import sys
import time
import wave

import numpy as np

from core import SR


def read_wav(path):
    with wave.open(path) as w:
        if (w.getframerate(), w.getnchannels(), w.getsampwidth()) != (SR, 1, 2):
            sys.exit(f"{path}: need 16 kHz mono 16-bit WAV")
        return np.frombuffer(w.readframes(w.getnframes()), "<i2").astype(np.float32) / 32768


def main(argv):
    names = "fermion,parakeet"
    if "--engines" in argv:
        i = argv.index("--engines")
        names = argv[i + 1]
        argv = argv[:i] + argv[i + 2:]
    clips = [(p, read_wav(p)) for p in argv]
    if not clips:
        sys.exit(__doc__)
    from engines import FermionEngine, ParakeetEngine

    engines = {"fermion": FermionEngine, "parakeet": ParakeetEngine}
    for name in names.split(","):
        e = engines[name]()
        t = time.perf_counter()
        try:
            e.start()
        except Exception as err:
            print(f"== {name}: could not start: {err}")
            continue
        print(f"== {name}: load {time.perf_counter() - t:.2f} s")
        try:
            e.transcribe(clips[0][1])  # warm-up, not timed
            for path, x in clips:
                t = time.perf_counter()
                text = e.transcribe(x)
                dt = time.perf_counter() - t
                print(f"{path}: {dt:.3f} s for {len(x) / SR:.1f} s audio, RTF {dt / (len(x) / SR):.3f}\n  {text}")
        finally:
            e.stop()


if __name__ == "__main__":
    main(sys.argv[1:])
