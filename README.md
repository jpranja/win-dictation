# win-dictation

Local push-to-talk dictation for Windows. Hold a key, speak, release: text appears at the cursor. Audio never leaves the laptop. See [PRD.md](PRD.md).

## Run (Windows, Python 3.12)
```
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python app.py
```
The app uses Parakeet v3 (int8) by default. First launch downloads the model from Hugging Face, so it needs internet once. Phonon-2.5: uncomment `fermion-research` in requirements.txt, then change `Engine` in app.py to `FermionEngine`.

Tray icon: grey idle, red recording, amber transcribing. Right-click it to switch **Push-to-talk / Toggle** or **Change key...**. Default key is Right Ctrl. Settings live in `%APPDATA%\win-dictation\settings.json`.

The Fn key is usually invisible to Windows (handled by keyboard firmware). Use "Change key..." and see whether your laptop reports it.

Dictated text goes through the Windows clipboard to paste, so clipboard history (Win+V) or cloud clipboard sync may record it. Turn those off if that matters.

## Build an exe (no Python needed on the target PC)
Push this folder to a GitHub repo (it is the repo root). Actions tab > build-exe > Run workflow. Download the `win-dictation` artifact, unzip, run `win-dictation.exe`.

## Benchmark on your laptop
Record a few clips, convert to 16 kHz mono 16-bit, then:
```
python bench.py clip1.wav clip2.wav
```
Prints load time, latency and real-time factor for Phonon-2.5 and Parakeet v3.

## Tests (any OS, no Windows libraries needed)
```
python3 -m venv .venv && .venv/bin/pip install numpy pytest && .venv/bin/pytest -q
```

## Credits and licences
Phonon-2.5 weights by [Fermion Research](https://www.fermionresearch.com/research/phonon-2.5), CC-BY-4.0, derived from NVIDIA Parakeet TDT 0.6B v3 (CC-BY-4.0). The `fermion-research` package is Apache-2.0. Credit both if you share this app.
