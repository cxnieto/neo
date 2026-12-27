"""Única fuente de verdad visual de NEO: color, tipografía y espaciado.

Noche sobre la bahía: azul tinta de fondo y un color por estado, que sale del orbe y tiñe lo que
NEO está haciendo. El ámbar es solo para el tiempo y para lo que espera tu respuesta. El panel web
usa los mismos valores.
"""
from __future__ import annotations

import sys

# ---------- superficies (de más profunda a más alta) ----------
BG = "#080c1a"        # fondo de la ventana
SURFACE = "#0f1530"   # paneles
RAISED = "#18214a"    # burbujas de NEO, campos de texto
BORDER = "#26315f"    # bordes de 1 px
HOVER = "#22306a"

# ---------- texto ----------
TEXT = "#eef2ff"
MUTED = "#a2adda"
COMMENT = "#6b78ad"   # estados apagados

# ---------- acentos ----------
SKY = "#8ab4ff"       # NEO en reposo, y el acento de la interfaz
MINT = "#64ffda"      # escucha
LILAC = "#c98be0"     # piensa
GREEN = "#7df0a8"     # habla
AMBER = "#ffc36b"     # tiempo, y "espero tu sí"
YELLOW = "#ffe08a"
RED = "#ff6b6b"
BLUE = "#4f7dff"      # tono frío para el interior del orbe

USER_BUBBLE = "#23336f"

# ---------- tipografía (Windows 11 trae Segoe UI Variable; fuera de Windows, Inter) ----------
_WIN = sys.platform == "win32"
FONT_FAMILY = "Segoe UI Variable Text" if _WIN else "Inter"
FONT_DISPLAY = "Segoe UI Variable Display" if _WIN else "Inter Display"
FONT_MONO = "Cascadia Mono" if _WIN else "DejaVu Sans Mono"

# Estado del orbe → color. Es el contrato que comparten orb.py y la vista.
STATE_COLORS: dict[str, str] = {
    "starting": COMMENT,
    "idle": SKY,
    "listening": MINT,
    "transcribing": MINT,
    "thinking": LILAC,
    "speaking": GREEN,
    "awaiting": AMBER,
    "paused": COMMENT,
    "error": RED,
}

# Colores secundarios del orbe por estado: el núcleo mezcla 3 lóbulos (estilo Siri).
STATE_GRADIENTS: dict[str, tuple[str, str, str]] = {
    "starting": (COMMENT, BLUE, SKY),
    "idle": (SKY, BLUE, LILAC),
    "listening": (MINT, BLUE, SKY),
    "transcribing": (MINT, SKY, BLUE),
    "thinking": (LILAC, SKY, BLUE),
    "speaking": (GREEN, MINT, BLUE),
    "awaiting": (AMBER, YELLOW, LILAC),
    "paused": (COMMENT, COMMENT, BLUE),
    "error": (RED, LILAC, AMBER),
}

# Energía base del orbe por estado (brillo y tamaño del halo), en [0, 1].
STATE_ENERGY: dict[str, float] = {
    "starting": 0.25, "idle": 0.35, "listening": 0.7, "transcribing": 0.6,
    "thinking": 0.65, "speaking": 0.8, "awaiting": 0.55, "paused": 0.12, "error": 0.7,
}

# Estado de reposo al que cae cualquier nombre desconocido.
DEFAULT_STATE = "idle"

# Texto del label de estado por cada estado del orbe.
STATE_LABELS: dict[str, str] = {
    "starting": "Despertando",
    "idle": "Di «Neo»",
    "listening": "Te escucho",
    "transcribing": "Un momento",
    "thinking": "Pienso",
    "speaking": "Hablo",
    "awaiting": "¿Sí o no?",
    "paused": "En pausa",
    "error": "Algo salió mal",
}


def state_color(state: str) -> str:
    """Color del orbe para un estado; cae a reposo si es desconocido."""
    return STATE_COLORS.get(state, STATE_COLORS[DEFAULT_STATE])


def state_gradient(state: str) -> tuple[str, str, str]:
    return STATE_GRADIENTS.get(state, STATE_GRADIENTS[DEFAULT_STATE])


def state_energy(state: str) -> float:
    return STATE_ENERGY.get(state, STATE_ENERGY[DEFAULT_STATE])


def state_label(state: str) -> str:
    return STATE_LABELS.get(state, STATE_LABELS[DEFAULT_STATE])


def hex_rgb(color: str) -> tuple[int, int, int]:
    return int(color[1:3], 16), int(color[3:5], 16), int(color[5:7], 16)


# ---------- burbujas del chat: fondo, texto, borde y lado ----------
BUBBLE = {
    "user": {"bg": USER_BUBBLE, "fg": TEXT, "border": USER_BUBBLE, "anchor": "e"},
    "neo": {"bg": BG, "fg": TEXT, "border": BG, "anchor": "w"},
    "sys": {"bg": BG, "fg": MUTED, "border": BG, "anchor": "center"},
}


def bubble_style(role: str) -> dict[str, str]:
    return BUBBLE.get(role, BUBBLE["neo"])
