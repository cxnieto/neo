# Changelog

## 2.1.0 — 2026-12-28

### Added
- Interrupt NEO by talking. It ignores its own echo; "para" only silences it, and a sentence becomes the next order
  (`BARGEIN_WORDS`).
- "Medir" in the panel, and `python -m neo.bench auto`: the latency of this PC with a synthetic voice, without recording
  anything and without sound.

## 2.0.0 — 2026-12-26

Not measured yet: voice and latency on a real PC. The tests replace the microphone, the models and Windows' own calls.

### Added
- Routines by voice or from the panel, with an optional time and days. Every step is checked before saving.
- Focus sessions, with a notice when a distracting window is in front (`DISTRACTIONS`).
- "My day": weather, deadlines, reminders, notes and focus.
- The local model on the clipboard: summarize, explain, fix, translate, shorten, list. What was copied is treated as
  material, never as orders, and the result can only be text.
- Command palette with a global shortcut (`PALETTE_HOTKEY`), snippets, dictionary, notes, calculator, window snapping.
- "Undo that" for volume, memory, notes, agenda, routines, snippets and dictionary.
- Orders for [Nodo](https://github.com/cxnieto/nodo): "abre Emberwisp", "instala Gridflare", "actualiza mis juegos".
- Panel: Today, Routines and Memory. NEO's memory can be read and deleted there.

### Changed
- New look for the window, the panel, the icon and the banner. The state is now the headline.
- Spoken dates carry their accents ("sábado", "miércoles").
### Fixed
- If Piper failed, the sentence went to Microsoft's voice service even with the cloud off. Now it is shown and not spoken
  unless `CLOUD_ENABLED=1` or `TTS_ENGINE=edge`.

## 2.0.0b1 — 2026-12-24

Beta: voice, models and latency are still to be measured on a real PC.

### Added
- NEO starts deciding after 300 ms of silence. Safe orders run right away; everything else waits for the full silence
  and is dropped if you keep talking.
- `neo.db` with every turn, stage times, outcome and reason; web panel at `127.0.0.1:8020` to review them.
- `python -m neo.bench`: latency per stage with your own recorded voice.
- Agenda by voice, questions about your files with the page, class recordings to deadlines, `.ics` export.
- intent-router, toolgate, durable-agent, cited-rag, study-tutor, class-scribe and llm-relay as
  pinned dependencies; `evals/routing.py` with evalgate in CI.
- Windows installer, and `neo --setup` to download the voice, models and GPU libraries with SHA-256 checks.

### Changed
- The cloud is off by default (`CLOUD_ENABLED`, replaces `BRAIN_FALLBACK_GROQ`), has a daily limit and only receives
  the question: no memory, no history, nothing that came from your files.
- `SILENCE_MS` goes from 800 to 600. If your `.env` sets it, change it there.
- The voiceprint runs on NumPy with the same weights. PyTorch is no longer needed.
- NEO starts without Ollama and says so; simple orders still work.

### Fixed
- "No confirmo" confirmed shutting down the PC. A negation now always wins.
- "Más alto" triggered the panic stop, and "apaga la música" was read as shutting down the PC.
- A comma sent simple orders to the LLM, and the final period that Whisper writes broke others.
- "Pon el volumen al treinta" and "quita el sonido" tried to open or close an app. Numbers in words now work.
- Latency ignored the wait for silence.
- `build.ps1` copied `.env`, with its API key, into the build.
- If the voiceprint check failed with a profile enrolled, the shutdown was allowed.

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
