# NEO — Asistente de IA por voz

NEO vive en la PC de Mr. C. Escucha de forma continua, reconoce cuándo le hablan
("Neo, ..."), transcribe, piensa y **responde en voz alta**. Corre desde la bandeja
del sistema con un HUD opcional.

## Flujo

```
micrófono → VAD (escucha activa) → wake word "Neo" → STT (Whisper) → cerebro (Groq) → TTS (edge-tts) → altavoces
```

## Stack

- **Escucha / VAD:** `sounddevice` + `webrtcvad` — detecta turnos de voz con preroll y cierre por silencio.
- **STT:** `faster-whisper` (local, GPU NVIDIA con fallback automático a CPU).
- **Cerebro:** Groq (`llama-3.3-70b-versatile` por defecto) con historial de conversación.
- **TTS:** `edge-tts` — voces neuronales en español (`es-MX-JorgeNeural` por defecto).
- **Interfaz:** HUD en Tkinter + icono de bandeja (`pystray`).

## Configuración

1. Copia `.env.example` a `.env` y pega tu `GROQ_API_KEY` (https://console.groq.com/keys).
2. (Opcional) Ajusta modelo, voz, palabras de activación y sensibilidad del VAD en `.env`.

Variables principales:

| Variable | Por defecto | Qué hace |
|---|---|---|
| `GROQ_MODEL` | `llama-3.3-70b-versatile` | Modelo del cerebro |
| `WHISPER_MODEL` | `small` | `tiny`/`base`/`small`/`medium`/`large-v3` |
| `WHISPER_DEVICE` | `auto` | `auto`/`cuda`/`cpu` |
| `WAKE_WORDS` | `neo,neón,leo` | Palabras que activan a NEO |
| `FOLLOWUP_SECONDS` | `12` | Ventana para seguir hablando sin repetir el wake word |
| `TTS_VOICE` | `es-MX-JorgeNeural` | Voz de salida (edge-tts) |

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
- [ ] Cerebro **100% local** sin API (modelo en la propia PC)
- [ ] Control de la PC (abrir apps, volumen, etc.)
- [ ] Memoria persistente
