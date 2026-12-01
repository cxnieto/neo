from __future__ import annotations

import io
import logging

from neo import config
from neo.brain import persona

log = logging.getLogger("neo.vision")

_CLIENT = None
_MAX_SIDE = 1280  # redimensiona la captura para acelerar al VLM


def _client():
    global _CLIENT
    if _CLIENT is None:
        from ollama import Client

        _CLIENT = Client(host=config.OLLAMA_HOST)
    return _CLIENT


def capture() -> bytes:
    """Captura la pantalla en memoria como PNG (no guarda archivo)."""
    from PIL import ImageGrab

    img = ImageGrab.grab(all_screens=True)
    img.thumbnail((_MAX_SIDE, _MAX_SIDE))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _is_missing_model(exc: Exception) -> bool:
    msg = str(exc).lower()
    return "not found" in msg or ("model" in msg and "pull" in msg)


def _describe(img: bytes, question: str) -> str:
    """Etapa 1: el VLM mira la pantalla (responde en inglés)."""
    instruction = (
        "You are looking at a screenshot of the user's computer screen. "
        "Describe what is shown, and if there is a question, answer it concisely."
    )
    if question.strip():
        instruction += f" Question: {question.strip()}"
    resp = _client().chat(
        model=config.VISION_MODEL,
        messages=[{"role": "user", "content": instruction, "images": [img]}],
        options={"num_predict": config.MAX_TOKENS},
    )
    return (resp["message"].get("content") or "").strip()


def _rephrase(question: str, raw: str) -> str:
    """Etapa 2: qwen responde en español, con la persona de NEO."""
    user = (
        f"Mr. C preguntó: «{question}». Otra parte de NEO miró su pantalla y reportó "
        f"(en inglés): «{raw}». Respóndele en español, breve y natural, como NEO. "
        "No menciones que la descripción venía en inglés ni que eres un modelo."
    )
    resp = _client().chat(
        model=config.OLLAMA_MODEL,
        messages=[
            {"role": "system", "content": persona.system_prompt()},
            {"role": "user", "content": user},
        ],
        # Mismo num_ctx/keep_alive que el cerebro: si cambian, Ollama recarga el modelo.
        options={"num_predict": config.MAX_TOKENS, "num_ctx": config.OLLAMA_NUM_CTX},
        keep_alive=config.OLLAMA_KEEP_ALIVE,
    )
    return (resp["message"].get("content") or "").strip()


# ---------- vigilancia continua de pantalla (on-demand) ----------

_WATCH_REF = None  # miniatura en gris de la última captura (numpy)
_WATCH_DIFF = 0.06  # fracción media de cambio para considerarlo "notable"


def _thumb_gray():
    """Miniatura 64x64 en gris de la pantalla, como array float (para diff barato)."""
    import numpy as np
    from PIL import ImageGrab

    img = ImageGrab.grab(all_screens=True).convert("L").resize((64, 64))
    return np.asarray(img, dtype=np.float32) / 255.0


def watch_reset() -> None:
    global _WATCH_REF
    try:
        _WATCH_REF = _thumb_gray()
    except Exception:  # noqa: BLE001
        log.exception("Error iniciando la vigilancia de pantalla")
        _WATCH_REF = None


def watch_tick() -> str:
    """Compara con la captura previa; si cambió mucho, la describe con el VLM."""
    global _WATCH_REF
    import numpy as np

    try:
        cur = _thumb_gray()
    except Exception:  # noqa: BLE001
        return ""
    if _WATCH_REF is None:
        _WATCH_REF = cur
        return ""
    diff = float(np.mean(np.abs(cur - _WATCH_REF)))
    _WATCH_REF = cur
    if diff < _WATCH_DIFF:
        return ""
    # Cambio notable: ahora sí, una mirada completa con el VLM.
    desc = look("¿Qué cambió o apareció en la pantalla?")
    return desc


def look(question: str = "") -> str:
    """Captura la pantalla, la interpreta y responde en español."""
    if not config.VISION_ENABLED:
        return "Mi visión está desactivada, Mr. C."

    try:
        img = capture()
    except Exception:  # noqa: BLE001
        log.exception("Error capturando la pantalla")
        return "No pude capturar la pantalla, Mr. C."

    try:
        raw = _describe(img, question)
    except Exception as exc:  # noqa: BLE001
        if _is_missing_model(exc):
            return (
                "Aún no tengo visión instalada, Mr. C. "
                "Descarga el modelo moondream para activarla."
            )
        log.exception("Error en el modelo de visión")
        return "No pude ver la pantalla, Mr. C."

    if not raw:
        return "No vi nada claro en la pantalla, Mr. C."

    try:
        return _rephrase(question, raw) or raw
    except Exception:  # noqa: BLE001
        log.exception("Error reformulando la visión en español")
        return raw
