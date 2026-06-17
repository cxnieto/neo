"""Orbe de estado de NEO: indicador autoanimado y aislado.

`appearance(state, t)` es una función **pura** (sin Tk): mapea un estado y un tiempo
en segundos a los parámetros de dibujo. La clase `Orb` la usa para animar un Canvas a
~30 fps. Importa tkinter de forma diferida, así `appearance()` se prueba sin pantalla.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import theme

# Tamaño del lienzo y geometría del orbe (en píxeles).
SIZE = 140
CENTER = SIZE / 2
MAX_R = SIZE / 2 - 10  # radio exterior con margen
FPS_MS = 33            # ~30 fps


@dataclass(frozen=True)
class Ring:
    radius: float  # radio normalizado [0,1]
    alpha: float   # opacidad [0,1] (1 = color pleno, 0 = se funde con el fondo)


@dataclass(frozen=True)
class Appearance:
    color: str                       # hex de la paleta Dracula
    core: float                      # radio del núcleo [0,1]
    arc: float | None = None         # ángulo inicial del arco en grados [0,360), None = sin arco
    arc_extent: float = 90.0         # longitud del arco en grados
    rings: list[Ring] = field(default_factory=list)


def _breathe(t: float, freq: float, base: float, amp: float) -> float:
    """Latido sinusoidal acotado a [0,1]."""
    value = base + amp * math.sin(2 * math.pi * freq * t)
    return max(0.0, min(1.0, value))


def _spin(t: float, deg_per_sec: float) -> float:
    """Ángulo del arco giratorio en [0,360)."""
    return (t * deg_per_sec) % 360.0


def _waves(t: float, period: float, count: int = 3) -> list[Ring]:
    """Anillos concéntricos que nacen en el centro, se expanden y se desvanecen."""
    rings: list[Ring] = []
    for i in range(count):
        phase = ((t / period) + i / count) % 1.0
        rings.append(Ring(radius=phase, alpha=max(0.0, 1.0 - phase)))
    return rings


def appearance(state: str, t: float) -> Appearance:
    """Parámetros de dibujo para `state` en el instante `t` (segundos)."""
    if state not in theme.STATE_COLORS:
        state = theme.DEFAULT_STATE
    color = theme.state_color(state)

    if state in ("starting", "idle"):
        return Appearance(color, core=_breathe(t, 0.4, 0.42, 0.06))
    if state == "listening":
        return Appearance(color, core=_breathe(t, 1.2, 0.55, 0.16))
    if state == "transcribing":
        return Appearance(color, core=0.5, arc=_spin(t, 200.0))
    if state == "thinking":
        return Appearance(color, core=0.5, arc=_spin(t, 320.0))
    if state == "speaking":
        return Appearance(color, core=_breathe(t, 2.0, 0.55, 0.12),
                          rings=_waves(t, period=1.2))
    if state == "awaiting":
        return Appearance(color, core=_breathe(t, 0.5, 0.5, 0.12))
    if state == "paused":
        return Appearance(color, core=0.32, rings=[Ring(radius=0.8, alpha=0.5)])
    # error: parpadeo breve (on/off).
    blink = 1.0 if math.sin(2 * math.pi * 6.0 * t) >= 0 else 0.0
    return Appearance(color, core=0.35 + 0.25 * blink)


def _blend(color: str, bg: str, alpha: float) -> str:
    """Mezcla `color` sobre `bg` según `alpha` (simula opacidad: Canvas no la soporta)."""
    alpha = max(0.0, min(1.0, alpha))
    cr, cg, cb = int(color[1:3], 16), int(color[3:5], 16), int(color[5:7], 16)
    br, bg_, bb = int(bg[1:3], 16), int(bg[3:5], 16), int(bg[5:7], 16)
    r = round(cr * alpha + br * (1 - alpha))
    g = round(cg * alpha + bg_ * (1 - alpha))
    b = round(cb * alpha + bb * (1 - alpha))
    return f"#{r:02x}{g:02x}{b:02x}"


class Orb:
    """Posee un Canvas y se anima solo con `after`. Corre 100% en el hilo de Tk."""

    def __init__(self, master) -> None:
        import time
        import tkinter as tk

        self._time = time.monotonic
        self.canvas = tk.Canvas(
            master, width=SIZE, height=SIZE, bg=theme.BG,
            highlightthickness=0, borderwidth=0,
        )
        self._state = "starting"
        self._t0 = self._time()
        self._draw()
        self.canvas.after(FPS_MS, self._tick)

    def set_state(self, name: str) -> None:
        """Cambia el estado y reinicia la fase de la animación."""
        if name not in theme.STATE_COLORS:
            name = theme.DEFAULT_STATE
        self._state = name
        self._t0 = self._time()

    def _tick(self) -> None:
        self._draw()
        self.canvas.after(FPS_MS, self._tick)

    def _draw(self) -> None:
        t = self._time() - self._t0
        a = appearance(self._state, t)
        c = self.canvas
        c.delete("all")

        # Anillos (de mayor a menor para que el centro quede encima).
        for ring in sorted(a.rings, key=lambda r: r.radius, reverse=True):
            r = ring.radius * MAX_R
            if r <= 0:
                continue
            color = _blend(a.color, theme.BG, ring.alpha)
            c.create_oval(CENTER - r, CENTER - r, CENTER + r, CENTER + r,
                          outline=color, width=2)

        # Arco giratorio (procesando).
        if a.arc is not None:
            ar = MAX_R * 0.82
            c.create_arc(CENTER - ar, CENTER - ar, CENTER + ar, CENTER + ar,
                         start=a.arc, extent=a.arc_extent, style="arc",
                         outline=a.color, width=4)

        # Núcleo.
        cr = a.core * MAX_R * 0.6
        if cr > 0:
            c.create_oval(CENTER - cr, CENTER - cr, CENTER + cr, CENTER + cr,
                          fill=a.color, outline="")
