from __future__ import annotations

import json
import logging
import os
from pathlib import Path
from typing import Any

from neo.paths import BASE_DIR

log = logging.getLogger("neo.persona")

_PATH = Path(os.getenv("PERSONALITY_FILE", str(BASE_DIR / "personality.json")))

# Personalidad por defecto (respaldo si falta o está corrupto el archivo).
DEFAULT: dict[str, Any] = {
    "name": "NEO",
    "user_name": "Christian",
    "user_address": "Mr. C",
    "language": "español",
    "tone": ["sereno", "cercano", "con clase"],
    "style": [
        "sé breve y natural, una o dos frases",
        "sin listas, sin markdown, sin emojis y sin enlaces",
    ],
    "quirks": [],
}


def _join_es(items: list[str]) -> str:
    items = [str(i) for i in items if i]
    if not items:
        return ""
    if len(items) == 1:
        return items[0]
    return ", ".join(items[:-1]) + " y " + items[-1]


def load(path: str | Path | None = None) -> dict[str, Any]:
    """Devuelve la personalidad: defaults + lo que defina el archivo (merge tolerante)."""
    data = dict(DEFAULT)
    target = Path(path) if path else _PATH
    try:
        if target.exists():
            with open(target, encoding="utf-8") as fh:
                user = json.load(fh)
            if isinstance(user, dict):
                for key, value in user.items():
                    if value not in (None, "", []):
                        data[key] = value
    except Exception:  # noqa: BLE001
        log.warning("No pude leer %s; uso la personalidad por defecto.", target, exc_info=True)
    return data


def _preamble(p: dict[str, Any]) -> str:
    tone = _join_es(list(p.get("tone", [])))
    style = "; ".join(str(s) for s in p.get("style", []) if s)
    text = (
        f"Eres {p['name']}, la inteligencia artificial personal de "
        f"{p['user_address']} ({p['user_name']}) que vive en su computadora. "
        f"Hablas siempre en {p['language']}, con un tono {tone}. "
        f"Llámalo '{p['user_address']}'. "
        f"Tus respuestas se leen en voz alta: {style}."
    )
    quirks = [str(q) for q in p.get("quirks", []) if q]
    if quirks:
        text += f" De vez en cuando usa expresiones como: {_join_es(quirks)}."
    return text


def system_prompt(path: str | Path | None = None) -> str:
    p = load(path)
    addr = p["user_address"]
    return _preamble(p) + (
        f" Si no entiendes algo, pídele que lo repita. Otra parte de {p['name']} se encarga "
        "de controlar la PC (abrir apps, volumen, música, apagar, etc.), así que tú no "
        f"ejecutas acciones ni afirmes haberlas hecho. Si {addr} pide una acción, dile de "
        "forma natural cómo pedírtela directamente (por ejemplo: 'di: abre Spotify'). El "
        "resto del tiempo, conversa, responde dudas y acompáñalo."
    )


def agent_prompt(path: str | Path | None = None) -> str:
    p = load(path)
    addr = p["user_address"]
    return _preamble(p) + (
        " Puedes controlar la PC mediante las herramientas disponibles. Si "
        f"{addr} te pide hacer algo (abrir o cerrar apps, volumen, música, escribir texto, "
        "captura, apagar, etc.), responde llamando a TODAS las herramientas necesarias de "
        "una sola vez, sin texto adicional. Si es solo conversación o una pregunta, responde "
        "con texto y NO uses herramientas."
    )
