<p align="center"><img src="img/banner.png" alt="NEO — local voice assistant for Windows" width="100%"></p>

# NEO — a local voice assistant for Windows

![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![LLM](https://img.shields.io/badge/LLM-Ollama%20local-000000)
![STT](https://img.shields.io/badge/STT-faster--whisper%20(GPU)-76B900?logo=nvidia&logoColor=white)
![TTS](https://img.shields.io/badge/TTS-Piper%20offline-5E81AC)
![CI](https://github.com/cxnieto/neo/actions/workflows/ci.yml/badge.svg)
![License](https://img.shields.io/badge/License-MIT-green)

NEO runs **on your PC, with no API keys required**. The cloud is off unless you turn it on. It listens
continuously, wakes up on "Neo, …", transcribes with Whisper, thinks with a local LLM
and **answers out loud while it is still thinking**. It controls the PC, remembers
facts about you, reads the screen and lives in the system tray with an optional overlay.

> Personal project by **Christian Xavier Nieto** ([@cxnieto](https://github.com/cxnieto)).
> Versión en español: [README.es.md](README.es.md).

<p align="center">
  <img src="img/neo-ui.png" alt="NEO main window: live orb, status, telemetry and conversation" width="760">
</p>

<p align="center">
  <img src="img/neo-panel.png" alt="NEO panel: the day on one line, a focus session and notes" width="760">
</p>

<p align="center">
  <img src="img/neo-states.gif" alt="The orb's states: idle, listening, thinking, speaking, awaiting a yes/no" width="200">
</p>

## How it works

```mermaid
flowchart LR
    mic([Microphone]) --> vad[VAD<br/>300 ms]
    vad --> stt[Whisper]
    stt --> route{What is it?}
    route -- simple order --> do[PC, agenda, memory]
    route -- "my files" --> rag[study-tutor + cited-rag<br/>every sentence checked]
    route -- anything else --> llm[Ollama qwen2.5]
    llm -- wants to act --> gate[toolgate + risk tiers]
    gate --> do
    do --> tts[Piper]
    llm -- talks --> tts
    rag --> tts
    tts --> spk([Speakers])
    subgraph worker [Background process]
        jobs[durable-agent<br/>class-scribe] --> db[(neo.db)]
        db --> panel[Web panel<br/>127.0.0.1:8020]
    end
    route -. every turn .-> db
```

**You can talk over it.** NEO hears its own voice coming out of the speakers, so it compares what it hears with what it
is saying: its echo is ignored, "para" or "espera" silences it, and three words of something else are taken as your next
order. If it knows your voice, nobody else, not even the TV, can interrupt it without saying "Neo".

**It works during the silence.** Waiting for you to finish is the slowest part of a voice assistant. NEO
transcribes and decides after 300 ms of silence. A safe, complete order ("turn the volume up") runs right then.
Anything else is prepared but not said or done until 600 ms; if you keep talking, the draft is thrown away.

**Two processes.** Voice never waits for the panel, for a class recording or for a PDF being indexed.

**Built from my other projects**, each pinned to one commit:

| Project | What it does in NEO |
|---|---|
| [intent-router](https://github.com/cxnieto/intent-router) | Recognizes simple orders without an LLM. If it is not sure, the rules decide, and then the LLM |
| [toolgate](https://github.com/cxnieto/toolgate) | Decides if something the LLM proposed runs, needs your yes, or is denied |
| [durable-agent](https://github.com/cxnieto/durable-agent) | Long jobs continue after a crash or a shutdown, without repeating steps |
| [study-tutor](https://github.com/cxnieto/study-tutor) + [cited-rag](https://github.com/cxnieto/cited-rag) | Read your PDF, Word and PowerPoint files; answer with the page, or say it is not there |
| [class-scribe](https://github.com/cxnieto/class-scribe) | Turns a class recording into deadlines for you to confirm |
| [llm-relay](https://github.com/cxnieto/llm-relay) | Optional cloud, with a daily spending limit |
| [evalgate](https://github.com/cxnieto/evalgate) | CI fails if NEO understands orders worse than before |

## What 2.0 borrows, and from whom

I went through about twenty assistants, launchers and dictation tools and kept one idea from each family. Everything
here runs on the PC and works by voice, from the palette and from the panel.

| Say or type | What happens | Where the idea comes from |
|---|---|---|
| "Study mode" | A **routine** of yours runs: several orders behind one sentence, by voice or at a set time | Alexa routines, Siri Shortcuts |
| "My day" | Weather, what is due, reminders and open notes, in one breath | Alexa+ and ChatGPT briefings |
| "Focus me for 50 minutes on Networks" | A timer. It speaks up if YouTube or similar is in front of you | Raycast Focus, Pomodoro apps |
| "Translate what I copied into English" | The local model works on the clipboard and leaves the result there. Also summarize, explain, fix, shorten | PowerToys Advanced Paste, Granola recipes |
| Ctrl + Alt + Space | The **palette**: routines, recent orders, snippets and a calculator from any program | Raycast, PowerToys Command Palette, Flow Launcher |
| "Paste my signature" | Snippets with `{fecha}`, `{hora}` and `{copiado}` | Espanso, Wispr Flow |
| "When you hear versel, it's Vercel" | A dictionary for names Whisper gets wrong | Wispr Flow, Superwhisper, Aqua Voice |
| "Undo that" | Volume, memory, notes, agenda and routines go back | My own |
| "Window to the left", "take a note: …", "what is 15% of 80" | Small things that should not need a model | Talon, AutoHotkey, OVOS and Leon skills |

NEO checks every step of a routine before saving it. A routine with a time may only contain steps that need no
permission, and shutting down the PC can never be part of one. Orders are in Spanish; the table translates them.

## Features

| Area | What NEO does |
|---|---|
| Voice loop | Continuous listening (VAD), wake word, barge-in: talk over it, say "para", or say "Neo" |
| Brain | Local Ollama model kept warm in VRAM, bounded context. Optional cloud that only ever receives your question |
| Study | "What's due this week?", "when is the midterm?", "what do my notes say about normalization?" with the page |
| Classes | Drop a recording in the panel; review the deadlines it found; export them as `.ics` |
| Panel | Your day on one line, routines, notes, editable memory, history, latency per stage and ✓/✗ to say if NEO got it right |
| PC control | Open/close apps (Start Menu index), volume, media keys, dictation, URLs, file search, lock/sleep/restart/shutdown |
| Agent | Multi-step plans from one sentence, confirmed by voice, learned from approved examples |
| Memory | Long-term facts, conversation history across sessions, aliases ("when I say the browser, open Brave") |
| Vision | "What's on my screen?" with a local VLM (moondream), on-demand screen watching |
| Proactive | Low battery and reminders without the wake word |
| Web | Weather (Open-Meteo) and quick answers (DuckDuckGo), no API keys |
| Safety | Risk tiers, strict "confirmo" for HIGH actions, voiceprint check, panic stop, audit log |
| UI | Live orb that reacts to your voice and NEO's, typed input, tray icon that changes with the state, "island" overlay with live captions |

## Design

The interface is built to read at a glance from across the desk:

- **The orb is the status.** An iridescent core (three color currents mixing, Siri-style)
  inside a thin instrument ring. Each state has its own color, and the word under the orb takes it and motion: it breathes
  at rest, follows your voice while listening, spins a comet arc while thinking and
  emits waves while speaking. The core reacts to the real audio level of the mic and of
  NEO's voice. Rendered with numpy + Pillow (~4 ms per frame); it stops drawing when the
  window is hidden, so the tray app costs nothing in the background.
- **Island overlay.** "Neo, show the overlay" puts a capsule at the top of the screen:
  a dot at rest that expands with the state and the last sentence while NEO works.
  Drag it anywhere; double-click opens the main window.
- **Typed input.** Everything you can say you can also type. HIGH-risk actions still
  require a spoken "confirmo" (a typed yes never shuts the PC down).
- **One source of truth.** Colors, fonts and per-state palettes live in `neo/ui/theme.py`;
  the logo, `neo.ico`, the banner and the GIF above are generated by
  `tools/make_assets.py` from the same renderer the app uses.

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
├── app.py            window + tray + voice        ├── worker.py   panel + long jobs
├── assistant.py      one turn, start to finish    ├── jobs.py     durable-agent jobs
├── store.py          neo.db: turns, times, errors, deadlines
├── guard.py          toolgate, with policy.toml   ├── safety.py   risk tiers, confirmation words
├── bench.py          latency with your own voice  ├── setup.py    first-run downloads, checked by SHA-256
├── audio/            listener (VAD) · stt · tts · voiceid · voiceprint (NumPy)
├── brain/            llm · agent (plans) · intents (rules) · router · cloud · persona
├── study/            agenda · library (your files) · calendar (.ics)
├── memory/ system/ ui/ panel/
evals/routing.py      evalgate suite for orders
installer/neo.iss     Windows installer (Inno Setup)
```

From source, your data (`.env`, databases, voices, logs) stays at the project root and is ignored by git.
Installed, it lives in `%LOCALAPPDATA%\NEO`, and updating or uninstalling does not delete it.

## Install

You need Windows 10/11 and [Ollama](https://ollama.com). An NVIDIA GPU is recommended; the CPU works, slower.

**Installer.** Build it with `build.ps1` or take it from the CI artifacts. It installs for your user, without
administrator rights, and then downloads the voice, the models and, if you have an NVIDIA GPU, its libraries. It is
not signed, so Windows SmartScreen will show a warning.

**From source.**

```powershell
git clone https://github.com/cxnieto/neo.git
Set-Location neo
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
.\.venv\Scripts\python.exe -m neo --setup --console   # voice, models, GPU libraries, router
```

## Run

```powershell
.\.venv\Scripts\python.exe -m neo            # --hidden starts it in the tray
.\.venv\Scripts\python.exe -m neo.selftest   # checks Ollama, Piper and routing without a mic
pwsh .\build.ps1                              # dist\NEO and, with Inno Setup 6, the installer
```

The panel is at <http://127.0.0.1:8020>. It only listens on your PC and refuses requests from other web pages.

## Measurements

Every number here comes from a command in this repository.

**Latency: not measured yet.** The goal is a median under one second from the end of your voice to the first sound.
No figure is published until it comes from a real PC with a real voice:

The panel measures it with one button, in *Rendimiento*: a synthetic voice says 60 phrases and NEO attends them with
its real models, without sound and without touching the PC (`python -m neo.bench auto`). That gives honest times, but
it does not say if NEO understands *you*. For that, with your voice:

```powershell
.\.venv\Scripts\python.exe -m neo.bench record   # read 60 phrases aloud, about 10 minutes
.\.venv\Scripts\python.exe -m neo.bench run      # writes bench\results\
```

The recordings are fed at real speed, so the wait for silence counts. The report has p50 and p90 per stage, the
number of phrases cut in two, the word error rate, the PC, the models and the commit. Daily use is measured the same
way: `python -m neo.metrics` or the panel.

**Understanding orders** (`python evals/routing.py`, 2026-12-24, 192 phrases). They were written by an LLM, not taken
from real use, and none of them is used for training.

| | Right | Wrong action | Left to the LLM |
|---|---:|---:|---:|
| NEO 2.0 before this router | 68 | 11 | 148 |
| Rules, after fixing what this test and synthetic voices showed | 71 | 5 | 151 |
| **Rules + router** | **110** | **3** | **114** |

"Left to the LLM" includes the phrases that belong there. evalgate calls rules + router "better" than rules alone:
+20.3 points, 95% interval +14.6 to +26.0. The router was trained on GitHub Actions
([results](https://github.com/cxnieto/intent-router/tree/neo-eval/evals/neo)) and its decisions are recorded in
`evals/router_decisions.json`. How the two are combined was chosen looking at these same phrases, so expect less on new
ones. `python evals/routing.py --router --own` repeats it on your PC with the 60 phrases of the benchmark.

**What counts as a success.** An action that does not fail is not proof that it was what you asked for. The panel
keeps both apart: how it ended is automatic, and whether it was right is only what you mark with ✓ or ✗. Unreviewed
turns are counted as unreviewed.

## Limits

- Whisper, qwen2.5 and Piper together on a real PC are still to be measured. On 2026-12-24 the 60 benchmark phrases were
  played with synthetic voices through Whisper small (ONNX, on a CPU), without the LLM or the router: 43 and 44 right
  with two voices, none cut in two. With a third voice Whisper rarely wrote "Neo" and only 12 phrases got through, before
  `meo` and `nio` were accepted too. How well it hears *your* "Neo" is the first thing to check.
- Questions about your files may take more than a second, because each sentence is checked before it is spoken.
- `class-scribe` misses deadlines; nothing reaches the calendar without your yes.
- The calendar is an `.ics` file, not a live connection.
- Recordings of your orders are kept 30 days, only on your PC. `KEEP_AUDIO_DAYS=0` turns that off.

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
| `EARLY_SILENCE_MS` / `SILENCE_MS` | `300` / `600` | When NEO starts deciding, and when your turn is over |
| `ROUTER_MODE` | `on` | `off`, `shadow` (opinion only) or `on`. Without a trained router, NEO uses its rules |
| `CLOUD_ENABLED` | `0` | Ask the cloud if Ollama fails, up to `CLOUD_DAILY_USD` a day |

All options with comments: [`.env.example`](.env.example).

## Tests

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest
```

They need no microphone, GPU or model: Ollama, Whisper, Piper and the speakers are replaced by fakes. CI runs them on
Linux and Windows, then builds the installer, installs it, checks the program, updates it and uninstalls it.

## License

MIT, see [LICENSE](LICENSE). Third-party code and models: [THIRD_PARTY.md](THIRD_PARTY.md).
