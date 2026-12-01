<p align="center"><img src="img/banner.png" alt="NEO — asistente de voz local para Windows" width="100%"></p>

# NEO — asistente de voz local para Windows

![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![LLM](https://img.shields.io/badge/LLM-Ollama%20local-000000)
![STT](https://img.shields.io/badge/STT-faster--whisper%20(GPU)-76B900?logo=nvidia&logoColor=white)
![TTS](https://img.shields.io/badge/TTS-Piper%20offline-5E81AC)
![CI](https://github.com/cxnieto/neo/actions/workflows/ci.yml/badge.svg)
![License](https://img.shields.io/badge/License-MIT-green)

NEO corre **entero en tu PC, sin nube ni claves de API**. Escucha de forma continua,
se activa con "Neo, …", transcribe con Whisper, piensa con un LLM local y **responde en
voz alta mientras todavía está pensando**. Controla la PC, recuerda cosas de ti, lee la
pantalla y vive en la bandeja del sistema con un HUD opcional.

> Proyecto personal de **Christian Xavier Nieto** ([@cxnieto](https://github.com/cxnieto)).
> English version: [README.md](README.md).

<p align="center">
  <img src="img/neo-ui.png" alt="Ventana de NEO: orbe en vivo, estado, telemetría y conversación" width="760">
</p>

<p align="center">
  <img src="img/neo-states.gif" alt="Estados del orbe: reposo, escuchando, pensando, hablando, esperando sí/no" width="200">
</p>

## Cómo funciona

```mermaid
flowchart LR
    mic([Micrófono]) --> vad[VAD<br/>webrtcvad]
    vad --> stt[STT<br/>faster-whisper · GPU]
    stt --> wake{"¿Dijo<br/>'Neo'?"}
    wake -- no --> drop([se ignora])
    wake -- sí --> router{¿Orden simple?}
    router -- sí --> regex[Intents<br/>regex · ~0 ms]
    router -- "no / compuesta" --> llm[LLM<br/>Ollama qwen2.5 · en VRAM]
    llm -- tool-calls --> plan[Plan + confirmación<br/>por voz]
    llm -- conversación --> split[Frases en<br/>streaming]
    regex --> safety[Niveles de riesgo<br/>LOW · CONFIRM · HIGH]
    plan --> safety
    safety --> pc[Control de la PC<br/>apps · volumen · música · sistema]
    split --> tts[Piper TTS<br/>proceso persistente]
    pc --> tts
    tts --> spk([Altavoces])
    spk -. "barge-in" .-> vad
```

**Híbrido a propósito.** Las órdenes simples ("Neo, sube el volumen") las resuelven
reglas deterministas al instante, sin pasar por el LLM. Solo lo compuesto o abierto va
al agente, que propone un plan, lo lee en voz alta y espera un "sí" antes de actuar.

**Voz en streaming.** La respuesta del LLM se corta en frases mientras llegan los
tokens. La frase 1 suena mientras la 2 todavía se genera y se sintetiza: oyes a NEO tras
la primera frase, no tras la respuesta completa. Piper corre como un único proceso vivo,
así la voz se carga una sola vez.

## Qué hace

| Área | Qué hace NEO |
|---|---|
| Voz | Escucha continua (VAD), wake word, barge-in (di "Neo" para interrumpirlo) |
| Cerebro | Modelo de Ollama fijo en VRAM, contexto acotado, respaldo opcional a Groq |
| Control de la PC | Abrir/cerrar apps (índice del menú Inicio), volumen, multimedia, dictado, URLs, buscar archivos, bloquear/suspender/reiniciar/apagar |
| Agente | Planes de varios pasos desde una frase, confirmados por voz y aprendidos de ejemplos aprobados |
| Memoria | Hechos de largo plazo, historial entre sesiones, alias ("cuando diga el navegador, abre Brave") |
| Visión | "¿Qué hay en mi pantalla?" con un VLM local (moondream) y vigilancia de pantalla a pedido |
| Proactividad | Batería baja y recordatorios sin wake word |
| Internet | Clima (Open-Meteo) y respuestas rápidas (DuckDuckGo), sin claves |
| Seguridad | Niveles de riesgo, "confirmo" estricto para HIGH, huella de voz, freno de pánico, auditoría |
| Interfaz | HUD en Tkinter con orbe animado, icono de bandeja, overlay siempre visible |

## Diseño

La interfaz está hecha para leerse de un vistazo desde lejos:

- **El orbe es el estado.** Un núcleo iridiscente (tres corrientes de color que se
  mezclan, estilo Siri) dentro de un anillo HUD estilo JARVIS. Cada estado tiene su
  paleta y su movimiento: respira en reposo, sigue tu voz al escuchar, gira un arco al
  pensar y emite ondas al hablar. El núcleo reacciona al nivel real del micrófono y de
  la voz de NEO. Se dibuja con numpy + Pillow (~4 ms por frame) y deja de dibujar si la
  ventana está oculta: en la bandeja no gasta CPU.
- **Overlay tipo isla.** "Neo, muestra el overlay" pone una cápsula arriba de la pantalla:
  un punto en reposo que se estira con el estado y la última frase mientras NEO trabaja.
  Se arrastra; doble clic abre la ventana.
- **Entrada escrita.** Todo lo que puedes decir lo puedes escribir. Las acciones de alto
  riesgo siguen exigiendo "confirmo" hablado (un sí escrito nunca apaga la PC).
- **Una sola fuente de verdad.** Colores, fuentes y paletas por estado viven en
  `neo/ui/theme.py`; el logo, `neo.ico`, el banner y el GIF salen de
  `tools/make_assets.py` con el mismo renderer que usa la app.

## Seguridad

Cada acción tiene un nivel de riesgo (fuente única en `neo/safety.py`):

- **LOW** (volumen, abrir app, multimedia, captura): se ejecuta al instante.
- **CONFIRM** (cerrar app, dictar, bloquear, suspender): pide un "sí".
- **HIGH** (apagar, reiniciar): exige decir **"confirmo"** y, si enrolaste tu voz, que
  sea la de Mr. C. Un plan con algún paso HIGH hereda la exigencia.
- **Freno de pánico:** "Neo, detente" cancela lo pendiente.
- **Auditoría:** cada acción ejecutada queda en `audit.log`; el texto dictado se redacta.

## Estructura

```
neo/
├── app.py            arranque: Assistant + ventana + bandeja
├── assistant.py      flujo de voz y decisiones (sin GUI, con tests)
├── config.py         configuración desde .env
├── metrics.py        latencia por turno → neo.log + latency.csv
├── safety.py         niveles de riesgo, palabras de confirmación, auditoría
├── proactive.py      monitores en segundo plano (batería, recordatorios, pantalla)
├── text.py           normalización, listas en español, cortador de frases
├── audio/            listener (VAD) · stt (Whisper) · tts (cadena Piper) · voiceid
├── brain/            llm (Ollama/Groq) · agent (planes) · intents (reglas) · persona · tools
├── memory/           facts · conversation · learning · reminders (SQLite)
├── system/           pc_control · app_launcher · vision · web
└── ui/               window · tray · orb (movimiento) · render (píxeles) · overlay · theme
tools/make_assets.py  logo, neo.ico, banner y GIF con el mismo renderer de la app
tests/                suite unittest, corre en cualquier SO (fakes de Ollama, Piper y audio)
```

Tus datos (`.env`, `piper/`, `voices/`, `*.db`, logs, `personality.json`) siguen en la
raíz del proyecto, fuera del paquete: una instalación existente no pierde nada.

## Requisitos

- Windows 10/11, Python 3.12; GPU NVIDIA recomendada (en CPU funciona, más lento).
- [Ollama](https://ollama.com) con el modelo: `ollama pull qwen2.5:7b-instruct`
- Visión opcional: `ollama pull moondream`
- **Piper**: `piper\piper.exe` y la voz `voices\es_MX-ald-medium.onnx` (+ `.onnx.json`),
  de las releases de Piper y de `rhasspy/piper-voices` en Hugging Face.

## Instalación

```powershell
git clone https://github.com/cxnieto/neo.git
Set-Location neo
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt   # las 2 líneas nvidia-*-cu12 son solo para GPU
Copy-Item .env.example .env
```

## Ejecutar

```powershell
.\.venv\Scripts\python.exe main.py            # o: python -m neo
.\.venv\Scripts\python.exe main.py --hidden   # arranca en la bandeja
.\.venv\Scripts\python.exe -m neo.selftest    # revisa Ollama, Piper y el ruteo sin micrófono
```

Ejecutable propio en `dist\NEO\NEO.exe` (assets, PyInstaller y carpetas de datos en un paso):

```powershell
powershell -ExecutionPolicy Bypass -File .\build.ps1          # -Clean para reconstruir todo
```

Arranque con Windows:

```powershell
powershell -ExecutionPolicy Bypass -File .\install_autostart.ps1            # instalar
powershell -ExecutionPolicy Bypass -File .\install_autostart.ps1 -Uninstall # quitar
```

## Ejemplos

- **Apps:** "Neo, abre Spotify" · "Neo, cierra Chrome"
- **Web:** "Neo, abre github.com" · "Neo, busca en internet recetas de pan"
- **Clima:** "Neo, qué clima hace en Panamá"
- **Archivos / escritorio:** "Neo, busca el archivo informe" · "Neo, muéstrame el escritorio"
- **Volumen y música:** "Neo, sube el volumen" · "Neo, siguiente canción"
- **Dictado:** "Neo, escribe: nos vemos mañana"
- **Recordatorios:** "Neo, recuérdame en 10 minutos sacar la ropa"
- **Memoria:** "Neo, recuerda que mi color favorito es el azul" · "¿qué recuerdas de mí?"
- **Compuestas (agente):** "Neo, abre Spotify y baja el volumen" → plan → "sí"
- **Voz / overlay / visión:** "Neo, aprende mi voz" · "Neo, activa el overlay" · "Neo, vigila la pantalla"
- **Sistema:** "Neo, apaga la PC" → "confirmo"

## Latencia

Cada turno registra cuánto tardó cada etapa, contando desde que terminas de hablar:

| Campo | Qué mide |
|---|---|
| `stt_ms` | transcripción de Whisper |
| `llm_first_ms` | primera frase (o resultado de la orden) lista |
| `first_audio_ms` | primer sonido en los altavoces: la latencia que percibes |
| `total_ms` | NEO terminó de hablar |

```powershell
.\.venv\Scripts\python.exe -m neo.metrics    # p50 / p90 por ruta (regex, agent, chat)
```

## Configuración clave

| Variable | Por defecto | Qué hace |
|---|---|---|
| `OLLAMA_MODEL` | `qwen2.5:7b-instruct` | LLM local |
| `OLLAMA_KEEP_ALIVE` | `-1` | Modelo fijo en VRAM (`-1` = siempre, `10m` = 10 minutos) |
| `OLLAMA_NUM_CTX` | `8192` | Ventana de contexto en cada llamada |
| `HISTORY_TURNS` | `12` | Turnos en RAM (los viejos siguen en `conversation.db`) |
| `STREAM_TTS` | `1` | Hablar frase por frase mientras el LLM genera |
| `WHISPER_MODEL` | `small` | Prueba `large-v3-turbo` para mejor español si te alcanza la VRAM |
| `WHISPER_HOTWORDS` | `Neo` | Sesga la transcripción hacia la wake word |
| `AGENT_ENABLED` | `1` | Agente con planes confirmados; `0` = solo reglas + charla |
| `BARGEIN_ENABLED` | `1` | Interrumpir a NEO diciendo "Neo" (mejor con audífonos) |
| `FOLLOWUP_SECONDS` | `0` | Segundos para seguir hablando sin repetir "Neo" |
| `BRAIN_FALLBACK_GROQ` | `1` | Usar Groq si Ollama falla y hay `GROQ_API_KEY` |

Todas las opciones comentadas: [`.env.example`](.env.example).

## Tests

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest
```

Cubren intents, planes del agente, el turno completo del asistente (ruteo,
confirmación, pánico, streaming, barge-in), el cliente de Ollama (keep-alive, historial
acotado, respaldo), la cadena de Piper (con un Piper falso), memoria, seguridad y la
animación del orbe. Corren en Linux en CI.

## Roadmap

- [x] Bucle de voz local: VAD, wake word, Whisper, Piper
- [x] Ruteo híbrido: reglas para lo simple, agente con planes confirmados
- [x] Memoria, aprendizaje, personalidad en datos, visión, proactividad, internet
- [x] Seguridad: niveles, confirmación estricta, huella de voz, auditoría, pánico
- [x] Respuestas en streaming, Piper persistente, métricas de latencia por turno
- [x] Rediseño visual: orbe reactivo, overlay tipo isla, entrada escrita, icono de bandeja por estado
- [x] Build en un paso (`build.ps1`)
- [ ] Video demo de 60 segundos
- [ ] Cliente MCP para que el agente use herramientas externas (calendario, Spotify)
- [ ] Modelo de wake word dedicado para liberar la GPU de Whisper siempre activo

## Licencia

MIT — ver [LICENSE](LICENSE).
