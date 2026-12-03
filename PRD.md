# win-dictation

> Hold a key, speak, release: your words appear at the cursor. Runs fully on a Windows laptop, nothing leaves the device.

| Status | Owner | Date |
|---|---|---|
| Approved, v3: key combos, floating recording indicator, runs in background (her test feedback) | Pranjali | 2026-12-03 |

---

## Problem
Pranjali's dictation app (Tenerife, built by a third party, closed source) is Mac-only and toggle-only (no push-to-talk). Her Windows laptop has no local, fast dictation tool. Cloud dictation sends her voice off the device.

## Goal
Local push-to-talk dictation on Windows that feels instant. Clean-room build from public models and docs; Tenerife is not decompiled or copied.

- [ ] Key release to text at the cursor in 0.5 s or less for a 5 s utterance, measured on her laptop (default target; revisit after the benchmark)
- [ ] No network traffic while dictating (checked in Resource Monitor)
- [ ] Output for a test WAV matches Fermion's own `fermion transcribe` output for the same file

```
hold key -> record mic (16 kHz mono) -> release -> local model (CPU) -> paste text at cursor
```

## Non-goals
- Windows first. No Mac version (Tenerife already covers Mac) and no Linux. Mobile is future scope, after Windows ships. No cloud or account. No live partial text while speaking. No voice commands or editing.
- No reuse of Tenerife code or assets.

## User stories

| Story | Acceptance criteria |
|---|---|
| As a Windows user I want to hold a key and speak so that text appears where my cursor is | Text lands in Notepad, a browser field and VS Code; nothing typed if the key is held under 0.3 s |
| As a privacy-minded user I want everything offline so that my voice never leaves the laptop | After the one-time model download, dictation works with Wi-Fi off |
| As a user I want to change the dictation key so that it fits my keyboard | Tray menu "Change key..." then press the new key; the new key works at once, no restart; it survives an app restart |
| As a user I want to switch between push-to-talk and toggle so that I can hold for short notes or tap for long dictation | Tray menu mode switch; push-to-talk records only while the key is held; toggle starts on one press and stops on the next; the choice survives a restart |
| As a user I want to see the state so that I know it hears me | Tray icon shows idle, recording and transcribing |
| As a user I want a real settings window so that I never hunt in a hidden tray menu | Opening the app (or double-clicking the tray icon) shows a small window with: push-to-talk or toggle, the current key and a "Change key" button, and a "Start with Windows" switch. Changes apply at once and survive a restart. Closing the window keeps the app running in the tray. |
| As a Windows user I want a key combination (for example Ctrl+Space) so that the key does not clash with keys that already do something | "Change key" accepts one key or a combination held together; push-to-talk records while all are held and stops when any is released; toggle starts and stops on the combination; saved across restarts; the label shows "Ctrl + Space" |
| As a user I want to see that it is listening without opening the app so that I never dictate into nothing | A small always-on-top indicator at the top of the screen appears while listening (animated) and while transcribing, never takes focus, and disappears when done. Style follows Tenerife's top-of-screen indicator (reference screenshot needed) |
| As a user I want it to run in the background so that I never open the app to dictate | After "Start with Windows" is ticked, the app starts hidden at sign-in and dictation works with no window open; closing the window does not stop dictation |
| As a user I want to download one thing and run it so that setup is easy | One zip, unzip, double-click. No Python, no pip, no first-run download: the speech model is inside the folder. Works with Wi-Fi off from the first launch. |

## Requirements

| Req | Priority |
|---|---|
| Global push-to-talk hotkey via a low-level keyboard hook, works in any app | must |
| Push-to-talk mode (default) and toggle mode, switchable from the tray menu | must |
| Changeable dictation key (press-to-capture from the tray menu); key and mode saved in a small JSON settings file | must |
| Mic capture at 16 kHz mono, one clip per key press | must |
| Key combinations (2-3 keys held together) for the dictation key, captured in the settings window | must |
| Floating status pill at the top of the screen: animated while listening, different animation while transcribing; no focus steal, click-through | must |
| Settings window (tkinter): mode radio, key display with "Change key" capture, "Start with Windows" switch; opens on launch and from the tray; closing hides it | must |
| Speech model bundled in the exe folder and loaded from disk; no network use at any time | must |
| Built exe zip produced by the GitHub Actions workflow, nothing to install | must |
| Engine for the exe: NVIDIA Parakeet TDT 0.6B v3 (int8 ONNX, in-process). Phonon-2.5 stays a later swap | must |
| Phonon-2.5 English (about 158 MB) through Fermion's `fermion-research` package on CPU, for the speed comparison | nice |
| Insert text by clipboard paste, then restore the previous clipboard | must |
| `bench.py` that prints load time, key-release-to-text latency and real-time factor for both engines | must |
| Clips longer than 30 s are cut at pauses (the ONNX export decodes whole clips) | must |
| 25-language Phonon-2.5, small recording overlay, a real `.exe` installer | nice |

## Research notes (as of 2026-11-24)
- Phonon-2.5 is by Fermion Research and derived from Parakeet TDT 0.6B v3. Weights CC-BY-4.0 (credit needed); the package code is Apache-2.0. Official pages: [launch post](https://www.fermionresearch.com/research/phonon-2.5), [English model card](https://huggingface.co/FermionResearch/Phonon-2.5-English), [PyPI](https://pypi.org/project/fermion-research/).
- Accuracy, Fermion's tables: English average WER 4.82 vs Parakeet v3 4.96 (leaderboard row); FLEURS 25-language 11.71 vs 13.26 (run by Fermion). Slightly better, not "just as accurate" to the decimal.
- Speed: Fermion gives no Phonon-2.5 figure; it says "about the same speed as Phonon-2" (143x real time on eight AMD Zen 5 cores, runtime not stated). No Windows measurement is published, so the fast claim is unverified until `bench.py` runs on her laptop.
- Phonon-2.5 runs on Windows CPUs via pip. The community ONNX export is slow on CPU (no fast 2-bit kernel), so the Fermion engine is the one to use.

## Open questions

| Question | Default I will use |
|---|---|
| Windows cannot see the Fn key on most laptops (it is handled by keyboard firmware) | Default key is Right Ctrl, changeable in the tray menu; test whether her laptop exposes Fn |
| Her laptop CPU, RAM and GPU | Assume a modern x86-64 CPU, no GPU; `bench.py` reports the real numbers |
| Stack | Python 3.12, `sounddevice`, a keyboard hook, `pystray` tray, `tkinter` settings window, packaged by PyInstaller on a GitHub Actions Windows runner |
| Zip size with the model inside (about 700 MB, my estimate) | Accept it; one download beats a first-run download. Model fetched in CI, not committed to git |
| Indicator look: Tenerife's exact animation is not visible to me | Build a calm pill (waveform bars from mic level while listening, three moving dots while transcribing); she sends a screenshot or clip of Tenerife's and I match it |
| Combo keys are also delivered to the active app (the hook does not block them) | Suggest combos that do nothing alone, for example Ctrl+Win or Right Ctrl+Right Shift; warn in README |
| Window look | Compact, minimal, one small window, no tabs (her UI taste profile); the designer step decides details |
