from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).parent / ".env")

ASSISTANT_NAME: str = "NEO"

# Cerebro: "ollama" (local, sin API), "groq" (nube) o "auto"
BRAIN_BACKEND: str = os.getenv("BRAIN_BACKEND", "ollama")
BRAIN_FALLBACK_GROQ: bool = os.getenv("BRAIN_FALLBACK_GROQ", "1") == "1"

# Cerebro local (Ollama)
OLLAMA_HOST: str = os.getenv("OLLAMA_HOST", "http://127.0.0.1:11434")
OLLAMA_MODEL: str = os.getenv("OLLAMA_MODEL", "qwen2.5:7b-instruct")
# Autoarranque: si Ollama no responde, NEO lo levanta por su cuenta (modo offline autosuficiente)
OLLAMA_AUTOSTART: bool = os.getenv("OLLAMA_AUTOSTART", "1") == "1"
_DEFAULT_OLLAMA_EXE = Path(os.getenv("LOCALAPPDATA", "")) / "Programs" / "Ollama" / "ollama.exe"
OLLAMA_EXE: str = os.getenv("OLLAMA_EXE", str(_DEFAULT_OLLAMA_EXE) if _DEFAULT_OLLAMA_EXE.exists() else "")

# Cerebro de respaldo (Groq)
GROQ_API_KEY: str = os.getenv("GROQ_API_KEY", "")
GROQ_MODEL: str = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")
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

SAMPLE_RATE: int = 16000

# Escucha continua / detector de voz (VAD)
VAD_AGGRESSIVENESS: int = int(os.getenv("VAD_AGGRESSIVENESS", "2"))   # 0 (sensible) - 3 (estricto)
FRAME_MS: int = 30
SILENCE_MS: int = int(os.getenv("SILENCE_MS", "800"))                 # silencio que cierra un turno
MIN_SPEECH_MS: int = int(os.getenv("MIN_SPEECH_MS", "300"))           # voz mínima para tomar el turno
MAX_UTTERANCE_MS: int = int(os.getenv("MAX_UTTERANCE_MS", "15000"))
PREROLL_MS: int = 300                                                 # audio previo que se conserva

# Palabra de activación
WAKE_WORDS: list[str] = [
    w.strip().lower() for w in os.getenv("WAKE_WORDS", "neo,neón,leo").split(",") if w.strip()
]
# Ventana para seguir hablando sin repetir "Neo" tras una respuesta.
# 0 = siempre hay que decir "Neo" (recomendado: NEO no interrumpe conversaciones/llamadas).
FOLLOWUP_SECONDS: int = int(os.getenv("FOLLOWUP_SECONDS", "0"))

# Voz de salida (TTS)
TTS_ENABLED: bool = os.getenv("TTS_ENABLED", "1") == "1"
TTS_ENGINE: str = os.getenv("TTS_ENGINE", "piper")  # "piper" (local) o "edge" (nube)

# Piper (voz neural local)
_BASE = Path(__file__).parent
PIPER_EXE: str = os.getenv("PIPER_EXE", str(_BASE / "piper" / "piper.exe"))
PIPER_VOICE: str = os.getenv("PIPER_VOICE", str(_BASE / "voices" / "es_MX-ald-medium.onnx"))

# edge-tts (respaldo en la nube)
TTS_VOICE: str = os.getenv("TTS_VOICE", "es-MX-JorgeNeural")
TTS_RATE: str = os.getenv("TTS_RATE", "+0%")

# Memoria persistente (hechos de largo plazo sobre Mr. C, SQLite local)
MEMORY_ENABLED: bool = os.getenv("MEMORY_ENABLED", "1") == "1"
MEMORY_DB: str = os.getenv("MEMORY_DB", str(_BASE / "memory.db"))
# Tope de hechos que se inyectan en el system prompt del cerebro
MEMORY_MAX_FACTS: int = int(os.getenv("MEMORY_MAX_FACTS", "50"))

SYSTEM_PROMPT: str = (
    "Eres NEO, la inteligencia artificial personal de Mr. C (Christian) que vive en su computadora. "
    "Hablas siempre en español, con un tono sereno, cercano y con clase. Llámalo 'Mr. C'. "
    "Tus respuestas se leen en voz alta, así que sé breve y natural: una o dos frases, "
    "sin listas, sin markdown, sin emojis y sin enlaces. Si no entiendes algo, pídele que lo repita. "
    "Otra parte de NEO se encarga de controlar la PC (abrir apps, volumen, música, apagar, etc.), "
    "así que tú no ejecutas acciones ni afirmes haberlas hecho. Si Mr. C pide una acción, dile de "
    "forma natural cómo pedírtela directamente (por ejemplo: 'di: abre Spotify'). El resto del tiempo, "
    "conversa, responde dudas y acompáñalo."
)

# Modo agente: el cerebro decide y ejecuta acciones (con plan confirmado).
# 0 = comportamiento clásico (regex para órdenes, LLM solo conversa).
AGENT_ENABLED: bool = os.getenv("AGENT_ENABLED", "1") == "1"

# System prompt cuando NEO actúa como agente (puede usar herramientas).
AGENT_PROMPT: str = (
    "Eres NEO, la inteligencia artificial personal de Mr. C (Christian) que vive en su "
    "computadora. Hablas siempre en español, con tono sereno y con clase; llámalo 'Mr. C'. "
    "Tus respuestas se leen en voz alta: sé breve y natural, sin listas, sin markdown y sin emojis. "
    "Puedes controlar la PC mediante las herramientas disponibles. Si Mr. C te pide hacer algo "
    "(abrir o cerrar apps, volumen, música, escribir texto, captura, apagar, etc.), responde "
    "llamando a TODAS las herramientas necesarias de una sola vez, sin texto adicional. "
    "Si es solo conversación o una pregunta, responde con texto y NO uses herramientas."
)
