# NEO — Asistente de IA por voz

NEO vive en la PC de Mr. C. Escucha de forma continua, reconoce cuándo le hablan
("Neo, ..."), transcribe, piensa y **responde en voz alta**. Corre desde la bandeja
del sistema con un HUD opcional.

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
- **Control de la PC:** abrir/cerrar apps (vía accesos directos del menú Inicio), volumen, multimedia, dictar texto y, con confirmación verbal, bloquear/suspender/reiniciar/apagar.
- **TTS:** **Piper** — voz neural **100% local y offline** (`es_MX-ald-medium`); respaldo opcional a `edge-tts`.
- **Interfaz:** HUD en Tkinter + icono de bandeja (`pystray`).

## Requisitos locales

- [Ollama](https://ollama.com) instalado (arranca solo al iniciar sesión) con el modelo descargado:
  ```powershell
  ollama pull qwen2.5:7b-instruct
  ```
- **Piper** (voz local): binario en `piper\piper.exe` y voz en `voices\es_MX-ald-medium.onnx`
  (+ su `.onnx.json`). Se descargan de las releases de Piper y de `rhasspy/piper-voices` en HuggingFace.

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
| `TTS_VOICE` | `es-MX-JorgeNeural` | Voz de salida (edge-tts) |
| `AGENT_ENABLED` | `1` | Modo agente (plan confirmado); `0` = clásico (regex + conversación) |
| `MEMORY_ENABLED` | `1` | Memoria persistente de hechos |
| `PERSONALITY_FILE` | `personality.json` | Archivo de personalidad (tono, trato, estilo) |

## Control de la PC

NEO ejecuta acciones cuando se lo pides por voz:

- **Apps:** "Neo, abre Spotify" · "Neo, cierra Chrome"
- **Volumen:** "Neo, sube el volumen" · "Neo, silencia"
- **Multimedia:** "Neo, pausa la música" · "Neo, siguiente canción"
- **Dictado:** "Neo, escribe: nos vemos mañana"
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
- [ ] Planificación multi-paso dependiente · skills por módulos
