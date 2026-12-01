"""Única fuente de verdad visual de NEO: color, tipografía y espaciado.

Fondo "espacio profundo" propio de NEO; los acentos son la paleta Dracula oficial
(https://draculatheme.com/contribute), que ya era la identidad del proyecto.
"""
from __future__ import annotations

import sys

# ---------- superficies (de más profunda a más alta) ----------
BG = "#0b0c16"        # fondo de la ventana
SURFACE = "#12142a"   # paneles
RAISED = "#1a1d3a"    # burbujas de NEO, campos de texto
BORDER = "#272b52"    # bordes de 1 px
HOVER = "#232750"

# ---------- texto ----------
TEXT = "#f0f1ff"
MUTED = "#8d92c0"
COMMENT = "#6272a4"   # Dracula comment: estados en reposo

# ---------- acentos (Dracula) ----------
CYAN = "#8be9fd"
GREEN = "#50fa7b"
PURPLE = "#bd93f9"
PINK = "#ff79c6"
ORANGE = "#ffb86c"
RED = "#ff5555"
YELLOW = "#f1fa8c"
BLUE = "#6c8cff"      # complemento frío para el gradiente del orbe

USER_BUBBLE = "#3a2d6e"  # violeta profundo: legible con texto claro

# ---------- tipografía (Windows 11 trae Segoe UI Variable; fuera de Windows, Inter) ----------
_WIN = sys.platform == "win32"
FONT_FAMILY = "Segoe UI Variable Text" if _WIN else "Inter"
FONT_DISPLAY = "Segoe UI Variable Display" if _WIN else "Inter Display"
FONT_MONO = "Cascadia Mono" if _WIN else "DejaVu Sans Mono"

# Estado del orbe → color. Es el contrato que comparten orb.py y la vista.
STATE_COLORS: dict[str, str] = {
    "starting": COMMENT,
    "idle": PURPLE,
    "listening": CYAN,
    "transcribing": CYAN,
    "thinking": PURPLE,
    "speaking": GREEN,
    "awaiting": YELLOW,
    "paused": COMMENT,
    "error": RED,
}

# Colores secundarios del orbe por estado: el núcleo mezcla 3 lóbulos (estilo Siri).
STATE_GRADIENTS: dict[str, tuple[str, str, str]] = {
    "starting": (COMMENT, BLUE, PURPLE),
    "idle": (PURPLE, BLUE, PINK),
    "listening": (CYAN, BLUE, PURPLE),
    "transcribing": (CYAN, PURPLE, BLUE),
    "thinking": (PURPLE, PINK, CYAN),
    "speaking": (GREEN, CYAN, PURPLE),
    "awaiting": (YELLOW, ORANGE, PINK),
    "paused": (COMMENT, COMMENT, BLUE),
    "error": (RED, PINK, ORANGE),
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
    "user": {"bg": USER_BUBBLE, "fg": TEXT, "border": "#5b46a8", "anchor": "e"},
    "neo": {"bg": RAISED, "fg": TEXT, "border": BORDER, "anchor": "w"},
    "sys": {"bg": BG, "fg": MUTED, "border": BG, "anchor": "center"},
}


def bubble_style(role: str) -> dict[str, str]:
    return BUBBLE.get(role, BUBBLE["neo"])
