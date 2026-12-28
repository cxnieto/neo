from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

from neo.paths import DATA_DIR

load_dotenv(DATA_DIR / ".env")

from neo.brain import persona  # noqa: E402  (lee PERSONALITY_FILE del .env)

ASSISTANT_NAME: str = "NEO"

# Cerebro: "ollama" (local, sin API), "groq" (nube) o "auto"
BRAIN_BACKEND: str = os.getenv("BRAIN_BACKEND", "ollama")
# Respaldo en la nube si el modelo local falla. Apagado: nada sale de la PC sin pedirlo.
CLOUD_ENABLED: bool = os.getenv("CLOUD_ENABLED", "0") == "1"

# Cerebro local (Ollama)
OLLAMA_HOST: str = os.getenv("OLLAMA_HOST", "http://127.0.0.1:11434")
OLLAMA_MODEL: str = os.getenv("OLLAMA_MODEL", "qwen2.5:7b-instruct")


def _keep_alive(raw: str) -> float | str:
    """Ollama acepta segundos (número; -1 = siempre) o duraciones tipo "10m"."""
    try:
        return float(raw)
    except ValueError:
        return raw


# Tiempo que el modelo queda en VRAM sin uso. -1 = siempre (sin arranque en frío).
OLLAMA_KEEP_ALIVE: float | str = _keep_alive(os.getenv("OLLAMA_KEEP_ALIVE", "-1"))
# Ventana de contexto explícita: evita que Ollama recorte en silencio el system prompt.
OLLAMA_NUM_CTX: int = int(os.getenv("OLLAMA_NUM_CTX", "8192"))
# Turnos (pregunta + respuesta) que el cerebro mantiene en RAM; el resto queda en disco.
HISTORY_TURNS: int = int(os.getenv("HISTORY_TURNS", "12"))
# Autoarranque: si Ollama no responde, NEO lo levanta por su cuenta (modo offline autosuficiente)
OLLAMA_AUTOSTART: bool = os.getenv("OLLAMA_AUTOSTART", "1") == "1"
_DEFAULT_OLLAMA_EXE = Path(os.getenv("LOCALAPPDATA", "")) / "Programs" / "Ollama" / "ollama.exe"
OLLAMA_EXE: str = os.getenv("OLLAMA_EXE", str(_DEFAULT_OLLAMA_EXE) if _DEFAULT_OLLAMA_EXE.exists() else "")

# Nube (por llm-relay: tope diario de gasto y corte si el proveedor falla). Precio en USD por
# millón de tokens: https://groq.com/pricing, leído el 2026-12-24.
GROQ_API_KEY: str = os.getenv("GROQ_API_KEY", "")
GROQ_MODEL: str = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")
CLOUD_URL: str = os.getenv("CLOUD_URL", "https://api.groq.com/openai/v1")
CLOUD_INPUT_PRICE: float = float(os.getenv("CLOUD_INPUT_PRICE", "0.33"))
CLOUD_OUTPUT_PRICE: float = float(os.getenv("CLOUD_OUTPUT_PRICE", "0.71"))
CLOUD_DAILY_USD: float = float(os.getenv("CLOUD_DAILY_USD", "0.05"))
CLOUD_TIMEOUT: float = float(os.getenv("CLOUD_TIMEOUT", "20"))
# Esfuerzo de razonamiento para modelos gpt-oss: "low" (rápido, ideal para voz), "medium", "high"
GROQ_REASONING_EFFORT: str = os.getenv("GROQ_REASONING_EFFORT", "low")
MAX_TOKENS: int = int(os.getenv("MAX_TOKENS", "1024"))

# Control de la PC (abrir/cerrar apps, volumen, multimedia, escribir, sistema)
PC_CONTROL_ENABLED: bool = os.getenv("PC_CONTROL_ENABLED", "1") == "1"
# En modo híbrido los comandos los resuelve intents.py; el LLM solo conversa.
# Pon a 1 para que además el modelo pueda invocar herramientas por su cuenta.
BRAIN_USE_TOOLS: bool = os.getenv("BRAIN_USE_TOOLS", "0") == "1"

# Voz a texto (STT)
WHISPER_MODEL: str = os.getenv("WHISPER_MODEL", "small")
WHISPER_DEVICE: str = os.getenv("WHISPER_DEVICE", "auto")
WHISPER_LANGUAGE: str = os.getenv("WHISPER_LANGUAGE", "es")
# Palabras que Whisper debe favorecer (la wake word): menos "Leo"/"Nel" por "Neo".
WHISPER_HOTWORDS: str = os.getenv("WHISPER_HOTWORDS", "Neo")

SAMPLE_RATE: int = 16000

# Escucha continua / detector de voz (VAD)
VAD_AGGRESSIVENESS: int = int(os.getenv("VAD_AGGRESSIVENESS", "2"))   # 0 (sensible) - 3 (estricto)
FRAME_MS: int = 30
# A los EARLY_SILENCE_MS NEO ya transcribe y decide; a los SILENCE_MS da el turno por cerrado.
# Entre los dos solo actúa si la orden es segura y está completa. Ver Assistant.EARLY.
EARLY_SILENCE_MS: int = int(os.getenv("EARLY_SILENCE_MS", "300"))
SILENCE_MS: int = int(os.getenv("SILENCE_MS", "600"))
MIN_SPEECH_MS: int = int(os.getenv("MIN_SPEECH_MS", "300"))           # voz mínima para tomar el turno
MAX_UTTERANCE_MS: int = int(os.getenv("MAX_UTTERANCE_MS", "15000"))
PREROLL_MS: int = 300                                                 # audio previo que se conserva

# Palabra de activación
WAKE_WORDS: list[str] = [
    w.strip().lower() for w in os.getenv("WAKE_WORDS", "neo,neón,leo,meo,nio").split(",") if w.strip()
]
# Ventana para seguir hablando sin repetir "Neo" tras una respuesta.
# 0 = siempre hay que decir "Neo" (recomendado: NEO no interrumpe conversaciones/llamadas).
FOLLOWUP_SECONDS: int = int(os.getenv("FOLLOWUP_SECONDS", "0"))

# Voz de salida (TTS)
TTS_ENABLED: bool = os.getenv("TTS_ENABLED", "1") == "1"
TTS_ENGINE: str = os.getenv("TTS_ENGINE", "piper")  # "piper" (local) o "edge" (nube)

# Piper (voz neural local)
_BASE = DATA_DIR
PIPER_EXE: str = os.getenv("PIPER_EXE", str(_BASE / "piper" / "piper.exe"))
PIPER_VOICE: str = os.getenv("PIPER_VOICE", str(_BASE / "voices" / "es_MX-ald-medium.onnx"))

# Streaming: NEO empieza a hablar con la primera frase mientras el LLM sigue escribiendo.
STREAM_TTS: bool = os.getenv("STREAM_TTS", "1") == "1"
# Frases más cortas que esto se juntan con la siguiente (la voz no suena entrecortada).
STREAM_MIN_CHARS: int = int(os.getenv("STREAM_MIN_CHARS", "20"))

# Registro de uso y latencias (panel: python -m neo.worker). METRICS_ENABLED=0 lo apaga.
METRICS_ENABLED: bool = os.getenv("METRICS_ENABLED", "1") == "1"
NEO_DB: str = os.getenv("NEO_DB", str(_BASE / "neo.db"))
# Audios de tus órdenes, solo en esta PC, para medir con tu voz. 0 = no guardar ninguno.
KEEP_AUDIO_DAYS: int = int(os.getenv("KEEP_AUDIO_DAYS", "30"))
AUDIO_DIR: str = os.getenv("AUDIO_DIR", str(_BASE / "audio"))

# edge-tts (respaldo en la nube)
TTS_VOICE: str = os.getenv("TTS_VOICE", "es-MX-JorgeNeural")
TTS_RATE: str = os.getenv("TTS_RATE", "+0%")

# Memoria persistente (hechos de largo plazo sobre Mr. C, SQLite local)
MEMORY_ENABLED: bool = os.getenv("MEMORY_ENABLED", "1") == "1"
MEMORY_DB: str = os.getenv("MEMORY_DB", str(_BASE / "memory.db"))
# Tope de hechos que se inyectan en el system prompt del cerebro
MEMORY_MAX_FACTS: int = int(os.getenv("MEMORY_MAX_FACTS", "50"))
# Cuántos hechos lee NEO en voz alta al preguntarle "¿qué recuerdas?" (el resto los resume)
MEMORY_RECALL_SPOKEN: int = int(os.getenv("MEMORY_RECALL_SPOKEN", "6"))

# Visión (que NEO "vea" la pantalla con un VLM local; descárgalo con: ollama pull moondream)
VISION_ENABLED: bool = os.getenv("VISION_ENABLED", "1") == "1"
VISION_MODEL: str = os.getenv("VISION_MODEL", "moondream")

# Aprendizaje (experiencias que funcionaron + alias explícitos, SQLite local)
LEARNING_ENABLED: bool = os.getenv("LEARNING_ENABLED", "1") == "1"
LEARNING_DB: str = os.getenv("LEARNING_DB", str(_BASE / "learning.db"))
# Cuántos ejemplos de experiencias pasadas se inyectan al agente como few-shot
LEARNING_HINTS: int = int(os.getenv("LEARNING_HINTS", "3"))

# Seguridad (Fase 9): auditoría de acciones + freno de pánico por voz
SECURITY_AUDIT: bool = os.getenv("SECURITY_AUDIT", "1") == "1"
AUDIT_LOG: str = os.getenv("AUDIT_LOG", str(_BASE / "audit.log"))
PANIC_ENABLED: bool = os.getenv("PANIC_ENABLED", "1") == "1"

# Router entrenado (intent-router): "off", "shadow" (solo opina y queda anotado) u "on".
ROUTER_MODE: str = os.getenv("ROUTER_MODE", "on")
ROUTER_MODEL: str = os.getenv("ROUTER_MODEL", str(_BASE / "router.npz"))
ROUTER_PHRASES: str = os.getenv("ROUTER_PHRASES", str(_BASE / "phrases.jsonl"))
# intent-router y cited-rag usan el mismo modelo de embeddings: una sola copia.
EMBED_DIR: str = os.getenv("EMBED_DIR", str(_BASE / "models" / "multilingual-e5-small"))
os.environ.setdefault("INTENT_ROUTER_MODEL", EMBED_DIR)
os.environ.setdefault("CITED_RAG_MODEL", EMBED_DIR)

# Estudio: índice de tus archivos y datos de study-tutor (fechas de examen).
LIBRARY_DB: str = os.getenv("LIBRARY_DB", str(_BASE / "library.db"))
JOBS_DB: str = os.getenv("JOBS_DB", str(_BASE / "jobs.db"))
RECORDINGS_DIR: str = os.getenv("RECORDINGS_DIR", str(_BASE / "recordings"))
CLASS_WHISPER_MODEL: str = os.getenv("CLASS_WHISPER_MODEL", "small")
PANEL_PORT: int = int(os.getenv("PANEL_PORT", "8020"))
WORKER_ENABLED: bool = os.getenv("WORKER_ENABLED", "1") == "1"

# Personalidad en datos: los prompts se arman desde personality.json (ver persona.py).
SYSTEM_PROMPT: str = persona.system_prompt()

# Modo agente: el cerebro decide y ejecuta acciones (con plan confirmado).
# 0 = comportamiento clásico (regex para órdenes, LLM solo conversa).
AGENT_ENABLED: bool = os.getenv("AGENT_ENABLED", "1") == "1"

# System prompt cuando NEO actúa como agente (puede usar herramientas).
AGENT_PROMPT: str = persona.agent_prompt()

# ----------------------------------------------------------------------
# Cercanía a JARVIS (features añadidas)
# ----------------------------------------------------------------------

# Memoria conversacional persistente entre sesiones (SQLite local).
CONVERSATION_ENABLED: bool = os.getenv("CONVERSATION_ENABLED", "1") == "1"
CONVERSATION_DB: str = os.getenv("CONVERSATION_DB", str(_BASE / "conversation.db"))
# Turnos recientes que se recargan al arrancar el cerebro.
CONVERSATION_TURNS: int = int(os.getenv("CONVERSATION_TURNS", "20"))
# Margen de retención: se conservan TURNS * KEEP_FACTOR turnos en disco.
CONVERSATION_KEEP_FACTOR: int = int(os.getenv("CONVERSATION_KEEP_FACTOR", "10"))

# Proactividad: NEO habla por iniciativa propia ante ciertos eventos locales.
PROACTIVE_ENABLED: bool = os.getenv("PROACTIVE_ENABLED", "1") == "1"
PROACTIVE_INTERVAL: int = int(os.getenv("PROACTIVE_INTERVAL", "30"))  # s entre chequeos
BATTERY_WARN_PERCENT: int = int(os.getenv("BATTERY_WARN_PERCENT", "20"))
BATTERY_COOLDOWN: int = int(os.getenv("BATTERY_COOLDOWN", "600"))  # s entre avisos
GREETING_ENABLED: bool = os.getenv("GREETING_ENABLED", "0") == "1"
# Temperatura: psutil no da temps fiables en Windows; default off.
TEMP_WATCH_ENABLED: bool = os.getenv("TEMP_WATCH_ENABLED", "0") == "1"
TEMP_WARN_C: int = int(os.getenv("TEMP_WARN_C", "85"))
REMINDERS_DB: str = os.getenv("REMINDERS_DB", str(_BASE / "reminders.db"))

# Acceso a internet (rompe el offline puro; solo se usa al pedirlo).
WEB_ENABLED: bool = os.getenv("WEB_ENABLED", "1") == "1"
WEB_TIMEOUT: int = int(os.getenv("WEB_TIMEOUT", "8"))
WEATHER_DEFAULT_CITY: str = os.getenv("WEATHER_DEFAULT_CITY", "Panamá")

# Identificación del hablante (voiceprint local con resemblyzer).
VOICEID_ENABLED: bool = os.getenv("VOICEID_ENABLED", "1") == "1"
VOICEID_PROFILE: str = os.getenv("VOICEID_PROFILE", str(_BASE / "voiceprint.npy"))
VOICEID_THRESHOLD: float = float(os.getenv("VOICEID_THRESHOLD", "0.72"))
VOICEID_ENROLL_SAMPLES: int = int(os.getenv("VOICEID_ENROLL_SAMPLES", "5"))
# Si no hay perfil enrolado, no bloquear (fail-open). 0 = bloquear acciones HIGH.
VOICEID_FAIL_OPEN: bool = os.getenv("VOICEID_FAIL_OPEN", "1") == "1"

# Visión continua (vigilar la pantalla). On-demand; default off.
VISION_WATCH_INTERVAL: int = int(os.getenv("VISION_WATCH_INTERVAL", "60"))  # s

# Paleta: el atajo que la abre desde cualquier programa. Vacío = sin atajo.
PALETTE_HOTKEY: str = os.getenv("PALETTE_HOTKEY", "ctrl+alt+space")
# Durante un enfoque, NEO avisa si la ventana de delante tiene una de estas palabras en el título.
DISTRACTIONS: list[str] = [w.strip().lower() for w in os.getenv(
    "DISTRACTIONS", "youtube,tiktok,instagram,facebook,twitch,netflix,reddit,steam").split(",") if w.strip()]

# Barge-in: interrumpir a NEO mientras habla diciendo la wake word.
BARGEIN_ENABLED: bool = os.getenv("BARGEIN_ENABLED", "1") == "1"

# Overlay HUD: orbe flotante always-on-top.
OVERLAY_ENABLED: bool = os.getenv("OVERLAY_ENABLED", "0") == "1"
