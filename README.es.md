<p align="center"><img src="img/banner.png" alt="NEO — asistente de voz local para Windows" width="100%"></p>

# NEO — asistente de voz local para Windows

![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![LLM](https://img.shields.io/badge/LLM-Ollama%20local-000000)
![STT](https://img.shields.io/badge/STT-faster--whisper%20(GPU)-76B900?logo=nvidia&logoColor=white)
![TTS](https://img.shields.io/badge/TTS-Piper%20offline-5E81AC)
![CI](https://github.com/cxnieto/neo/actions/workflows/ci.yml/badge.svg)
![License](https://img.shields.io/badge/License-MIT-green)

NEO corre **en tu PC, sin claves de API**. La nube está apagada salvo que la actives. Escucha de forma continua,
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
    mic([Micrófono]) --> vad[VAD<br/>300 ms]
    vad --> stt[Whisper]
    stt --> route{¿Qué es?}
    route -- orden simple --> do[PC, agenda, memoria]
    route -- "mis archivos" --> rag[study-tutor + cited-rag<br/>cada frase comprobada]
    route -- lo demás --> llm[Ollama qwen2.5]
    llm -- quiere actuar --> gate[toolgate + niveles de riesgo]
    gate --> do
    do --> tts[Piper]
    llm -- conversa --> tts
    rag --> tts
    tts --> spk([Altavoces])
    subgraph worker [Proceso de fondo]
        jobs[durable-agent<br/>class-scribe] --> db[(neo.db)]
        db --> panel[Panel web<br/>127.0.0.1:8020]
    end
    route -. cada turno .-> db
```

**Trabaja durante el silencio.** Lo más lento de un asistente de voz es esperar a que termines. NEO transcribe y
decide a los 300 ms de silencio. Una orden segura y completa ("sube el volumen") se cumple ahí mismo. Lo demás se
prepara, pero no se dice ni se hace hasta los 600 ms; si sigues hablando, el borrador se tira.

**Dos procesos.** La voz nunca espera al panel, a una grabación de clase ni a un PDF que se está indexando.

**Hecho con mis otros proyectos**, cada uno fijado a un commit:

| Proyecto | Qué hace en NEO |
|---|---|
| [intent-router](https://github.com/cxnieto/intent-router) | Reconoce órdenes simples sin LLM. Si no está seguro, deciden las reglas y luego el LLM |
| [toolgate](https://github.com/cxnieto/toolgate) | Decide si lo que propone el LLM se hace, pide tu sí o se niega |
| [durable-agent](https://github.com/cxnieto/durable-agent) | Los trabajos largos siguen tras una caída o un apagado, sin repetir pasos |
| [study-tutor](https://github.com/cxnieto/study-tutor) + [cited-rag](https://github.com/cxnieto/cited-rag) | Leen tus PDF, Word y PowerPoint; responden con la página, o dicen que no está |
| [class-scribe](https://github.com/cxnieto/class-scribe) | Convierte la grabación de una clase en entregas por confirmar |
| [llm-relay](https://github.com/cxnieto/llm-relay) | Nube opcional, con tope diario de gasto |
| [evalgate](https://github.com/cxnieto/evalgate) | El CI falla si NEO entiende las órdenes peor que antes |

## Qué hace

| Área | Qué hace NEO |
|---|---|
| Voz | Escucha continua (VAD), wake word, barge-in (di "Neo" para interrumpirlo) |
| Cerebro | Modelo de Ollama fijo en VRAM, contexto acotado. Nube opcional que solo recibe tu pregunta |
| Estudio | "¿Qué entrego esta semana?", "¿cuándo es el parcial?", "¿qué dicen mis apuntes sobre normalización?" con la página |
| Clases | Sube una grabación al panel, revisa las entregas que encontró y expórtalas como `.ics` |
| Panel | Historial, latencia por etapa, errores, órdenes por día y ✓/✗ para decir si NEO acertó |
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

## Instalación

Necesitas Windows 10/11 y [Ollama](https://ollama.com). Se recomienda una GPU NVIDIA; con CPU funciona, más lento.

**Instalador.** Se crea con `build.ps1` o se baja de los artefactos del CI. Instala para tu usuario, sin permisos de
administrador, y luego descarga la voz, los modelos y, si tienes GPU NVIDIA, sus librerías. No está firmado: Windows
SmartScreen mostrará un aviso.

**Desde el código.**

```powershell
git clone https://github.com/cxnieto/neo.git
Set-Location neo
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
.\.venv\Scripts\python.exe -m neo --setup --console   # voz, modelos, librerías de GPU y router
```

Desde el código, tus datos (`.env`, bases, voces, logs) quedan en la raíz del proyecto, fuera de git. Instalado,
viven en `%LOCALAPPDATA%\NEO`; actualizar o desinstalar no los borra.

## Ejecutar

```powershell
.\.venv\Scripts\python.exe -m neo            # --hidden lo abre en la bandeja
.\.venv\Scripts\python.exe -m neo.selftest   # revisa Ollama, Piper y el ruteo sin micrófono
pwsh .\build.ps1                              # dist\NEO y, con Inno Setup 6, el instalador
```

El panel está en <http://127.0.0.1:8020>. Solo escucha en tu PC y rechaza peticiones de otras páginas.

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

## Mediciones

Toda cifra sale de un comando de este repositorio.

**Latencia: sin medir todavía.** La meta es una mediana menor a un segundo, desde el final de tu voz hasta el primer
sonido. No se publica ninguna cifra hasta que salga de una PC real con una voz real:

```powershell
.\.venv\Scripts\python.exe -m neo.bench record   # lees 60 frases, unos 10 minutos
.\.venv\Scripts\python.exe -m neo.bench run      # escribe bench\results\
```

**Entender órdenes** (`python evals/routing.py`, 2026-12-24, 192 frases escritas por un LLM, no de uso real, y que no
se usan para entrenar): solo con reglas, 71 aciertos y 5 acciones equivocadas; **reglas + router, 110 aciertos y 3
equivocadas**. evalgate lo da por mejor: +20.3 puntos, intervalo del 95% de +14.6 a +26.0. La forma de combinarlos se
eligió mirando estas mismas frases, así que con frases nuevas espera menos.

**Qué cuenta como acierto.** Que una acción no falle no prueba que era la que pediste. El panel separa las dos cosas:
cómo terminó es automático; si acertó es solo lo que marcas con ✓ o ✗.

## Límites

- Falta medir Whisper, qwen2.5 y Piper juntos en una PC real. El 2026-12-24 las 60 frases del banco pasaron con voces
  sintéticas por Whisper small (ONNX, en CPU), sin LLM ni router: 43 y 44 aciertos con dos voces, ninguna frase cortada.
  Con una tercera, Whisper casi nunca escribió "Neo" y solo llegaron 12, antes de aceptar también `meo` y `nio`.
- Las preguntas sobre tus archivos pueden pasar de un segundo: cada frase se comprueba antes de decirla.
- `class-scribe` se salta entregas; nada llega al calendario sin tu sí.
- El calendario es un archivo `.ics`, no una conexión en vivo.
- Los audios de tus órdenes se guardan 30 días, solo en tu PC. `KEEP_AUDIO_DAYS=0` lo apaga.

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
| `EARLY_SILENCE_MS` / `SILENCE_MS` | `300` / `600` | Cuándo empieza a decidir y cuándo da tu turno por cerrado |
| `ROUTER_MODE` | `on` | `off`, `shadow` (solo opina) u `on`. Sin router entrenado usa las reglas |
| `CLOUD_ENABLED` | `0` | Preguntar a la nube si Ollama falla, hasta `CLOUD_DAILY_USD` al día |

Todas las opciones comentadas: [`.env.example`](.env.example).

## Tests

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest
```

No necesitan micrófono, GPU ni modelos. El CI las corre en Linux y Windows; después crea el instalador, lo instala,
revisa el programa, lo actualiza y lo desinstala.

## Licencia

MIT, ver [LICENSE](LICENSE). Código y modelos de terceros: [THIRD_PARTY.md](THIRD_PARTY.md).
