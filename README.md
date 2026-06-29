# NEO — Asistente de IA por voz, 100% local

![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![Cerebro](https://img.shields.io/badge/Cerebro-Ollama%20local-000000)
![STT](https://img.shields.io/badge/STT-faster--whisper%20(GPU)-76B900?logo=nvidia&logoColor=white)
![Voz](https://img.shields.io/badge/TTS-Piper%20offline-5E81AC)
![License](https://img.shields.io/badge/License-MIT-green)

NEO es un asistente de voz que corre **enteramente en tu PC, sin nubes ni APIs**:
escucha de forma continua, reconoce cuándo le hablan ("Neo, ..."), transcribe,
piensa con un LLM local y **responde en voz alta**. Controla la PC, recuerda, ve la
pantalla y vive en la bandeja del sistema con un HUD opcional.

> Proyecto personal de **Christian Xavier Nieto** ([@Christx0521](https://github.com/Christx0521)).

<!-- TODO: reemplazar por una captura/GIF real del orbe y el HUD en acción. -->
<p align="center">
  <img src="docs/img/neo-orb.png" alt="NEO — orbe de estados y HUD" width="600">
  <br><em>(Captura pendiente: orbe de 9 estados + HUD, tema Dracula.)</em>
</p>

## Flujo

```
micrófono → VAD (escucha activa) → wake word "Neo" → STT (Whisper) → cerebro (Ollama local) → herramientas / TTS → altavoces
```

## Stack

- **Escucha / VAD:** `sounddevice` + `webrtcvad` — detecta turnos de voz con preroll y cierre por silencio.
- **STT:** `faster-whisper` (local, GPU NVIDIA con fallback automático a CPU).
- **Cerebro:** **Ollama local** (`qwen2.5:7b-instruct`, sin API). En modo híbrido solo conversa; respaldo opcional a Groq.
- **Órdenes (híbrido):** `intents.py` reconoce comandos simples de forma determinista (sin LLM) y los ejecuta al instante; lo compuesto o por objetivo lo arma el **agente** (`agent.py`), que propone un plan, lo confirma por voz y lo ejecuta.
- **Memoria (`memory.py`):** hechos de largo plazo sobre Mr. C en SQLite local; se inyectan en el cerebro. "Neo, recuerda que…", "olvida…", "¿qué recuerdas de mí?".
- **Personalidad (`persona.py` + `personality.json`):** tono, trato y estilo editables a mano, sin tocar código.
- **Control de la PC:** abrir/cerrar apps (vía accesos directos del menú Inicio), volumen, multimedia, dictar texto, abrir páginas web, mostrar el escritorio, buscar archivos y, con confirmación verbal, bloquear/suspender/reiniciar/apagar.
- **Proactividad (`proactive.py`):** NEO habla por iniciativa propia ante eventos locales (batería baja, recordatorios vencidos) sin esperar el wake word.
- **Memoria conversacional (`conversation.py`):** recupera el hilo de la última sesión al arrancar; la charla no empieza en blanco cada vez.
- **Internet (`web.py`):** clima (Open-Meteo) y búsqueda rápida (DuckDuckGo), sin API key. Solo se usa al pedirlo; el resto sigue offline.
- **Identificación de voz (`voiceid.py`):** voiceprint local (`resemblyzer`); las acciones de alto riesgo exigen que la voz sea la de Mr. C.
- **TTS:** **Piper** — voz neural **100% local y offline** (`es_MX-ald-medium`); respaldo opcional a `edge-tts`. Interrumpible en caliente (barge-in) diciendo la wake word.
- **Interfaz:** HUD en Tkinter + icono de bandeja (`pystray`) + **overlay flotante** opcional (orbe always-on-top).

## Requisitos locales

- [Ollama](https://ollama.com) instalado (arranca solo al iniciar sesión) con el modelo descargado:
  ```powershell
  ollama pull qwen2.5:7b-instruct
  ```
- **Piper** (voz local): binario en `piper\piper.exe` y voz en `voices\es_MX-ald-medium.onnx`
  (+ su `.onnx.json`). Se descargan de las releases de Piper y de `rhasspy/piper-voices` en HuggingFace.

## Instalación

```powershell
git clone https://github.com/Christx0521/neo.git
cd neo
py -3.12 -m venv .venv                 # Python 3.12
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt        # las 2 líneas nvidia-*-cu12 son solo para GPU; omítelas en CPU
Copy-Item .env.example .env            # ajusta lo que necesites
```

Coloca el binario de Piper en `piper\piper.exe` y la voz en `voices\` (ver Requisitos),
y deja Ollama corriendo con el modelo descargado. Luego salta a [Ejecutar](#ejecutar).

## Configuración

1. Copia `.env.example` a `.env`.
2. El cerebro es local por defecto; no necesitas clave para usarlo. Solo pega `GROQ_API_KEY` si quieres el respaldo en la nube.
3. (Opcional) Ajusta modelo, voz, palabras de activación y sensibilidad del VAD en `.env`.

Variables principales:

| Variable | Por defecto | Qué hace |
|---|---|---|
| `BRAIN_BACKEND` | `ollama` | `ollama` (local), `groq` (nube) o `auto` |
| `OLLAMA_MODEL` | `qwen2.5:7b-instruct` | Modelo local del cerebro |
| `BRAIN_FALLBACK_GROQ` | `1` | Caer a Groq si Ollama no responde |
| `PC_CONTROL_ENABLED` | `1` | Habilita el control de la PC |
| `WHISPER_MODEL` | `small` | `tiny`/`base`/`small`/`medium`/`large-v3` |
| `WHISPER_DEVICE` | `auto` | `auto`/`cuda`/`cpu` |
| `WAKE_WORDS` | `neo,neón,leo` | Palabras que activan a NEO |
| `FOLLOWUP_SECONDS` | `12` | Ventana para seguir hablando sin repetir el wake word |
| `TTS_ENGINE` | `piper` | Motor de voz: `piper` (local/offline) o `edge` (nube) |
| `PIPER_VOICE` | `es_MX-ald-medium` | Voz de Piper (cuando `TTS_ENGINE=piper`) |
| `TTS_VOICE` | `es-MX-JorgeNeural` | Voz de edge-tts (solo si `TTS_ENGINE=edge`) |
| `AGENT_ENABLED` | `1` | Modo agente (plan confirmado); `0` = clásico (regex + conversación) |
| `MEMORY_ENABLED` | `1` | Memoria persistente de hechos |
| `PERSONALITY_FILE` | `personality.json` | Archivo de personalidad (tono, trato, estilo) |

## Control de la PC

NEO ejecuta acciones cuando se lo pides por voz:

- **Apps:** "Neo, abre Spotify" · "Neo, cierra Chrome"
- **Web:** "Neo, abre github.com" · "Neo, busca en internet recetas de pan"
- **Clima:** "Neo, qué clima hace en Panamá"
- **Archivos / escritorio:** "Neo, busca el archivo informe" · "Neo, muéstrame el escritorio"
- **Volumen:** "Neo, sube el volumen" · "Neo, silencia"
- **Multimedia:** "Neo, pausa la música" · "Neo, siguiente canción"
- **Dictado:** "Neo, escribe: nos vemos mañana"
- **Recordatorios:** "Neo, recuérdame en 10 minutos sacar la ropa"
- **Voz / overlay / visión:** "Neo, aprende mi voz" · "Neo, activa el overlay" · "Neo, vigila la pantalla"
- **Sistema (pide confirmación):** "Neo, apaga la PC" → responde, y tú confirmas o cancelas.

## Seguridad

NEO clasifica cada acción por riesgo (fuente única en `safety.py`) y nunca ejecuta a ciegas:

- **LOW** (volumen, abrir app, multimedia, captura): se ejecuta al instante.
- **CONFIRM** (cerrar app, dictar texto, bloquear, suspender): pide un "sí".
- **HIGH** (apagar, reiniciar): exige decir **"confirmo"** — un "sí/ok/dale" casual **no** basta (evita disparos por algo oído de pasada). Un plan del agente que incluya un paso HIGH hereda esa exigencia.
- **Freno de pánico:** di **"Neo, detente"** (o "para todo", "cancela todo") y NEO aborta lo que esté pendiente y sigue escuchando.
- **Auditoría:** cada acción ejecutada se registra en `audit.log` (el texto dictado se redacta, nunca se guarda literal).

Flags en `.env`: `SECURITY_AUDIT`, `PANIC_ENABLED`, `AUDIT_LOG`.

## Ejecutar

```powershell
C:\Proyectos\neo\.venv\Scripts\python.exe C:\Proyectos\neo\neo.py
```

Con `--hidden` arranca minimizado en la bandeja (usado por el autostart).

## Arranque automático con Windows

```powershell
C:\Proyectos\neo\.venv\Scripts\python.exe -V  # comprueba el venv
powershell -ExecutionPolicy Bypass -File C:\Proyectos\neo\install_autostart.ps1            # instalar
powershell -ExecutionPolicy Bypass -File C:\Proyectos\neo\install_autostart.ps1 -Uninstall # quitar
```

Crea un acceso directo en la carpeta de Inicio que lanza NEO oculto (`pythonw --hidden`)
al iniciar sesión.

## Uso

- Di **"Neo, ..."** seguido de lo que quieras. NEO responde hablando.
- Durante los siguientes segundos puedes seguir hablándole sin repetir "Neo".
- Desde la bandeja: mostrar/ocultar el HUD, pausar la escucha o salir.

## Tests

Suite con `unittest` (sin dependencias extra) que cubre intents, memoria, agente,
conversación, proactividad, recordatorios, identificación de voz, internet y orbe:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

## Roadmap

- [x] Escucha activa con VAD + wake word
- [x] STT local (faster-whisper, GPU)
- [x] Cerebro conversacional
- [x] Voz de salida (TTS)
- [x] Bandeja + autostart
- [x] Cerebro **100% local** sin API (Ollama en la propia PC)
- [x] Control de la PC (apps, volumen, multimedia, dictado, sistema)
- [x] Memoria persistente (hechos de largo plazo sobre Mr. C, SQLite)
- [x] Modo agente con plan confirmado (órdenes compuestas / por objetivo)
- [x] Personalidad en datos (`personality.json`)
- [x] Aprendizaje (experiencias que funcionaron + alias explícitos)
- [x] Visión: leer/describir la pantalla (`vision.py`, requiere `ollama pull moondream`)
- [x] Capa de seguridad (tiers de riesgo, confirmación estricta, auditoría, freno de pánico)
- [x] Proactividad (batería, recordatorios) — NEO habla por iniciativa propia
- [x] Memoria conversacional persistente entre sesiones
- [x] Internet bajo demanda (clima, búsqueda) sin API key
- [x] Identificación de voz para acciones de alto riesgo (`resemblyzer`)
- [x] Visión continua on-demand · overlay flotante · barge-in
- [ ] Planificación multi-paso dependiente · skills por módulos
