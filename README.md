# win-dictation

Local push-to-talk dictation for Windows. Hold a key, speak, release: text appears at the cursor. Audio never leaves the laptop. See [PRD.md](PRD.md).

## Install (Windows, no Python)
1. Download the zip, right-click > Extract All.
2. Open the folder, double-click `win-dictation.exe` (SmartScreen: More info > Run anyway).
3. A small settings window opens. When it says "Ready", hold Right Ctrl and talk.

The speech model (Parakeet v3, int8) is inside the folder in `model\`. No download, works with Wi-Fi off. Keep `model\` next to the exe.

A small dark pill appears at the top of the screen while you talk (moving bars) and while it transcribes (moving dots), even with the window closed.

Settings window: **Hold to talk / Tap to toggle**, **Change key** (click it, hold one key or a combination like Ctrl + Space, release; Esc cancels; up to 3 keys), **Start with Windows**. Closing the window keeps the app running in the tray; click the tray dot to bring it back. Settings are saved in `%APPDATA%\win-dictation\settings.json`; errors are in `%APPDATA%\win-dictation\log.txt`.

The Fn key is usually invisible to Windows (handled by keyboard firmware). Use "Change key" and see whether your laptop reports it.

Combo keys still reach the app you are typing in, so pick combos that do nothing alone (Ctrl + Win, Right Ctrl + Right Shift). Left and right Ctrl, Shift, Alt count as the same key in a combo.

Opening the exe a second time does nothing (one copy only): use the tray dot. Hotkeys and paste do not work while an admin (elevated) window has focus.

Dictated text goes through the Windows clipboard to paste, so clipboard history (Win+V) or cloud clipboard sync may record it. Turn those off if that matters.

## Run from source (Windows, Python 3.12)
```
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python app.py
```
Without a `model\` folder next to `app.py`, the first launch downloads the model from Hugging Face (internet once). Phonon-2.5: uncomment `fermion-research` in requirements.txt, then change `Engine` in app.py to `FermionEngine`.

## Build the zip
Push this folder to a GitHub repo (it is the repo root). Actions tab > build-exe > Run workflow. The job tests, builds, adds the model, checks it loads offline, and uploads the `win-dictation` artifact (about 700 MB). Zip that folder to share it.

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
