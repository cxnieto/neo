# NEO — a local voice assistant for Windows

![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![LLM](https://img.shields.io/badge/LLM-Ollama%20local-000000)
![STT](https://img.shields.io/badge/STT-faster--whisper%20(GPU)-76B900?logo=nvidia&logoColor=white)
![TTS](https://img.shields.io/badge/TTS-Piper%20offline-5E81AC)
![CI](https://github.com/cxnieto/neo/actions/workflows/ci.yml/badge.svg)
![License](https://img.shields.io/badge/License-MIT-green)

NEO runs **entirely on your PC, no cloud and no API keys required**. It listens
continuously, wakes up on "Neo, …", transcribes with Whisper, thinks with a local LLM
and **answers out loud while it is still thinking**. It controls the PC, remembers
facts about you, reads the screen and lives in the system tray with an optional HUD.

> Personal project by **Christian Xavier Nieto** ([@cxnieto](https://github.com/cxnieto)).
> Versión en español: [README.es.md](README.es.md).

<p align="center">
  <img src="img/neo-img.jpg" alt="NEO HUD: state orb and console (Dracula theme)" width="600">
</p>

## How it works

```mermaid
flowchart LR
    mic([Microphone]) --> vad[VAD<br/>webrtcvad]
    vad --> stt[STT<br/>faster-whisper · GPU]
    stt --> wake{"Wake word<br/>'Neo'?"}
    wake -- no --> drop([ignored])
    wake -- yes --> router{Simple command?}
    router -- yes --> regex[Intents<br/>regex · ~0 ms]
    router -- "no / compound" --> llm[LLM<br/>Ollama qwen2.5 · warm]
    llm -- tool calls --> plan[Plan + spoken<br/>confirmation]
    llm -- conversation --> split[Sentence splitter<br/>streaming]
    regex --> safety[Safety tiers<br/>LOW · CONFIRM · HIGH]
    plan --> safety
    safety --> pc[PC control<br/>apps · volume · media · system]
    split --> tts[Piper TTS<br/>persistent process]
    pc --> tts
    tts --> spk([Speakers])
    spk -. "barge-in" .-> vad
```

**Hybrid by design.** Simple commands ("Neo, turn the volume up") are matched by
deterministic rules and run instantly, without touching the LLM. Only compound or
open-ended requests go to the agent, which proposes a plan, reads it back and waits
for a spoken "yes" before doing anything.

**Streaming voice.** The LLM reply is split into sentences as tokens arrive. Sentence 1
is spoken while sentence 2 is still being generated and synthesized, so you hear the
first words after the first sentence instead of after the whole answer. Piper runs as a
single long-lived process, so the voice model loads once.

## Features

| Area | What NEO does |
|---|---|
| Voice loop | Continuous listening (VAD), wake word, barge-in (say "Neo" to interrupt) |
| Brain | Local Ollama model kept warm in VRAM, bounded context, optional Groq fallback |
| PC control | Open/close apps (Start Menu index), volume, media keys, dictation, URLs, file search, lock/sleep/restart/shutdown |
| Agent | Multi-step plans from one sentence, confirmed by voice, learned from approved examples |
| Memory | Long-term facts, conversation history across sessions, aliases ("when I say the browser, open Brave") |
| Vision | "What's on my screen?" with a local VLM (moondream), on-demand screen watching |
| Proactive | Low battery and reminders without the wake word |
| Web | Weather (Open-Meteo) and quick answers (DuckDuckGo), no API keys |
| Safety | Risk tiers, strict "confirmo" for HIGH actions, voiceprint check, panic stop, audit log |
| UI | Tkinter HUD with an animated state orb, tray icon, always-on-top overlay |

## Safety model

Every action has a risk tier (single source of truth in `neo/safety.py`):

- **LOW** (volume, open app, media, screenshot): runs immediately.
- **CONFIRM** (close app, type text, lock, sleep): asks for a "yes".
- **HIGH** (shutdown, restart): requires the word **"confirmo"** and, if a voiceprint is
  enrolled, Mr. C's voice. A plan with any HIGH step inherits the requirement.
- **Panic stop:** "Neo, detente" cancels anything pending.
- **Audit:** every executed action goes to `audit.log`; dictated text is redacted.

## Project layout

```
neo/
├── app.py            composition root: Assistant + window + tray
├── assistant.py      voice pipeline and decision flow (no GUI, unit-tested)
├── config.py         settings from .env
├── metrics.py        per-turn latency → neo.log + latency.csv
├── safety.py         risk tiers, confirmation words, audit log
├── proactive.py      background monitors (battery, reminders, screen watch)
├── text.py           normalization, Spanish lists, sentence splitter
├── audio/            listener (VAD) · stt (Whisper) · tts (Piper pipeline) · voiceid
├── brain/            llm (Ollama/Groq) · agent (plans) · intents (rules) · persona · tools
├── memory/           facts · conversation · learning · reminders (SQLite)
├── system/           pc_control · app_launcher · vision · web
└── ui/               window · tray · orb · overlay · theme
tests/                unittest suite, runs on any OS (fakes for Ollama, Piper and audio)
```

User data (`.env`, `piper/`, `voices/`, `*.db`, logs, `personality.json`) stays at the
project root, outside the package.

## Requirements

- Windows 10/11, Python 3.12, an NVIDIA GPU is recommended (CPU works, slower).
- [Ollama](https://ollama.com) with the model: `ollama pull qwen2.5:7b-instruct`
- Optional vision model: `ollama pull moondream`
- **Piper**: `piper\piper.exe` and the voice `voices\es_MX-ald-medium.onnx` (+ `.onnx.json`)
  from the Piper releases and `rhasspy/piper-voices` on Hugging Face.

## Install

```powershell
git clone https://github.com/cxnieto/neo.git
Set-Location neo
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt   # the two nvidia-*-cu12 lines are only for GPU
Copy-Item .env.example .env
```

## Run

```powershell
.\.venv\Scripts\python.exe main.py            # or: python -m neo
.\.venv\Scripts\python.exe main.py --hidden   # start in the tray
.\.venv\Scripts\python.exe -m neo.selftest    # check Ollama, Piper and routing without a mic
```

Start with Windows:

```powershell
powershell -ExecutionPolicy Bypass -File .\install_autostart.ps1            # install
powershell -ExecutionPolicy Bypass -File .\install_autostart.ps1 -Uninstall # remove
```

## Latency

Each turn logs how long every stage took, measured from the end of your sentence:

| Field | Meaning |
|---|---|
| `stt_ms` | Whisper transcription |
| `llm_first_ms` | first sentence (or command result) ready |
| `first_audio_ms` | first sound out of the speakers: the latency you perceive |
| `total_ms` | NEO finished talking |

```powershell
.\.venv\Scripts\python.exe -m neo.metrics    # p50 / p90 per route (regex, agent, chat)
```

## Key settings

| Variable | Default | Purpose |
|---|---|---|
| `OLLAMA_MODEL` | `qwen2.5:7b-instruct` | Local LLM |
| `OLLAMA_KEEP_ALIVE` | `-1` | Keep the model in VRAM (`-1` = forever, `10m` = 10 minutes) |
| `OLLAMA_NUM_CTX` | `8192` | Context window sent on every call |
| `HISTORY_TURNS` | `12` | Turns kept in RAM (older ones stay in `conversation.db`) |
| `STREAM_TTS` | `1` | Speak sentence by sentence while the LLM generates |
| `WHISPER_MODEL` | `small` | Try `large-v3-turbo` for better Spanish if VRAM allows |
| `WHISPER_HOTWORDS` | `Neo` | Bias transcription towards the wake word |
| `AGENT_ENABLED` | `1` | Agent with confirmed plans; `0` = rules + chat only |
| `BARGEIN_ENABLED` | `1` | Interrupt NEO by saying "Neo" (best with headphones) |
| `FOLLOWUP_SECONDS` | `0` | Seconds to keep listening without the wake word |
| `BRAIN_FALLBACK_GROQ` | `1` | Use Groq if Ollama fails and `GROQ_API_KEY` is set |

All options with comments: [`.env.example`](.env.example).

## Tests

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest
```

The suite covers intents, agent plans, the full assistant turn (routing, confirmation,
panic, streaming, barge-in), the Ollama client (keep-alive, bounded history, fallback),
the Piper pipeline (with a fake Piper process), memory, safety and the orb animation.
It runs on Linux in CI.

## Roadmap

- [x] Local voice loop: VAD, wake word, Whisper, Piper
- [x] Hybrid routing: rules for simple commands, agent with confirmed plans
- [x] Memory, learning, personality as data, vision, proactivity, web
- [x] Safety layer: tiers, strict confirmation, voiceprint, audit, panic stop
- [x] Streaming replies, persistent Piper, per-turn latency metrics
- [ ] 60-second demo video
- [ ] MCP client so the agent can use external tools (calendar, Spotify)
- [ ] Dedicated wake-word model to free the GPU from always-on Whisper

## License

MIT — see [LICENSE](LICENSE).
