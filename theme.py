"""Única fuente de verdad de color para la GUI de NEO (paleta Dracula oficial)."""
from __future__ import annotations

# Paleta Dracula oficial (https://draculatheme.com/contribute) — fija, no inventada.
BG = "#282a36"
PANEL = "#44475a"
TEXT = "#f8f8f2"
COMMENT = "#6272a4"
CYAN = "#8be9fd"
GREEN = "#50fa7b"
PURPLE = "#bd93f9"
PINK = "#ff79c6"
ORANGE = "#ffb86c"
RED = "#ff5555"
YELLOW = "#f1fa8c"

# Estado del orbe → color. Es el contrato que comparten orb.py y la vista.
STATE_COLORS: dict[str, str] = {
    "starting": COMMENT,
    "idle": COMMENT,
    "listening": CYAN,
    "transcribing": CYAN,
    "thinking": PURPLE,
    "speaking": GREEN,
    "awaiting": YELLOW,
    "paused": COMMENT,
    "error": RED,
}

# Estado de reposo al que cae cualquier nombre desconocido.
DEFAULT_STATE = "idle"

# Texto del label de estado por cada estado del orbe.
STATE_LABELS: dict[str, str] = {
    "starting": "Iniciando...",
    "idle": "En reposo · di \"Neo, ...\"",
    "listening": "Escuchando...",
    "transcribing": "Transcribiendo...",
    "thinking": "Pensando...",
    "speaking": "Hablando...",
    "awaiting": "Esperando tu sí/no...",
    "paused": "Escucha en pausa",
    "error": "Algo salió mal",
}


def state_color(state: str) -> str:
    """Color del orbe para un estado; cae a reposo si es desconocido."""
    return STATE_COLORS.get(state, STATE_COLORS[DEFAULT_STATE])


def state_label(state: str) -> str:
    return STATE_LABELS.get(state, STATE_LABELS[DEFAULT_STATE])


# ---------- helpers de burbujas del chat ----------
# fondo, color de texto y anclado de cada autor en el chat.
BUBBLE = {
    "user": {"bg": PURPLE, "fg": BG, "anchor": "e"},
    "neo": {"bg": PANEL, "fg": TEXT, "anchor": "w"},
    "sys": {"bg": BG, "fg": COMMENT, "anchor": "center"},
}


def bubble_style(role: str) -> dict[str, str]:
    return BUBBLE.get(role, BUBBLE["neo"])
