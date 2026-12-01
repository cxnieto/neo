# Changelog

## 1.2.0 — 2026-12-01

### Added
- Typed input: an entry bar in the main window and suggestion chips. Typed turns use
  the same routing as voice; HIGH-risk confirmations still require the spoken word.
- Live audio levels (`neo/audio/levels.py`) from the mic and from NEO's voice drive the orb.
- Island overlay: a top-of-screen capsule that expands with the state and live captions.
- Tray icon and tooltip follow the assistant state.
- Per-turn latency shown in the window (`latency` event).
- `build.ps1`: assets + PyInstaller + data folders in one step.
- `tools/make_assets.py`: logo, multi-size `neo.ico`, README banner and states GIF.

### Changed
- New visual identity: deep-space background with the Dracula accents, iridescent orb
  with a JARVIS-style HUD ring rendered by `neo/ui/render.py`, cross-fade between states.
- Main window: sidebar with orb, status pill and telemetry; chat with timestamps, a
  "thinking" indicator and an empty state; dark title bar on Windows 11.
- Orb runs at 30 fps and pauses while the window is hidden.

## 1.1.1 — 2026-10-16
- Tests independent of the local `.env`; clear error when the Ollama model is missing.

## 1.1.0 — 2026-10-16
- Package layout by layer, streaming replies, persistent Piper, latency metrics, CI.
