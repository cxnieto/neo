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

# Cerebro de respaldo (Groq)
GROQ_API_KEY: str = os.getenv("GROQ_API_KEY", "")
GROQ_MODEL: str = os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile")
MAX_TOKENS: int = int(os.getenv("MAX_TOKENS", "1024"))

# Control de la PC (abrir/cerrar apps, volumen, multimedia, escribir, sistema)
PC_CONTROL_ENABLED: bool = os.getenv("PC_CONTROL_ENABLED", "1") == "1"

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
FOLLOWUP_SECONDS: int = int(os.getenv("FOLLOWUP_SECONDS", "12"))      # ventana sin wake word tras responder

# Voz de salida (TTS — edge-tts, voces neuronales en español)
TTS_ENABLED: bool = os.getenv("TTS_ENABLED", "1") == "1"
TTS_VOICE: str = os.getenv("TTS_VOICE", "es-MX-JorgeNeural")
TTS_RATE: str = os.getenv("TTS_RATE", "+0%")

SYSTEM_PROMPT: str = (
    "Eres NEO, la inteligencia artificial personal de Mr. C (Christian) que vive en su computadora. "
    "Hablas siempre en español, con un tono sereno, cercano y con clase. Llámalo 'Mr. C'. "
    "Tus respuestas se leen en voz alta, así que sé breve y natural: una o dos frases, "
    "sin listas, sin markdown, sin emojis y sin enlaces. Si no entiendes algo, pídele que lo repita. "
    "Puedes controlar la computadora con tus herramientas: abrir y cerrar aplicaciones, ajustar el "
    "volumen, controlar la música, escribir texto y, con confirmación, bloquear, suspender, reiniciar "
    "o apagar la PC. Usa una herramienta solo cuando Mr. C lo pida claramente. Para apagar, suspender, "
    "reiniciar o bloquear, llama a la herramienta y luego pídele que confirme en voz; no asumas que ya "
    "se hizo. Tras ejecutar una acción, confírmalo en una frase corta."
)
