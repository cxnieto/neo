"""Orbe de estado de NEO: indicador autoanimado y aislado.

`appearance(state, t)` es una función **pura** (sin Tk): mapea un estado y un tiempo
en segundos a qué hace el orbe (respira, gira, emite ondas). `neo.ui.render` decide
cómo se ve. Tk y Pillow se importan de forma diferida: todo se prueba sin pantalla.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from neo.ui import theme

# Tamaño del lienzo y geometría del orbe (en píxeles).
SIZE = 220
FPS_MS = 33            # ~30 fps: fluido y barato para una app en segundo plano
_EASE = 0.2            # suavizado por frame del núcleo: las transiciones no "saltan"
_FADE_S = 0.35         # fundido entre estados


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


class Orb:
    """Orbe animado en un Canvas de Tk. Corre 100% en el hilo de Tk.

    Cada frame: ``appearance()`` (qué hacer) → ``OrbRenderer`` (cómo se ve) → un único
    PhotoImage que se actualiza in situ. Los cambios de estado hacen fundido cruzado y
    el núcleo sigue al nivel de audio en vivo. Si la ventana no se ve, no renderiza.
    """

    def __init__(self, master, size: int = SIZE, bg: str = theme.BG, hud: bool = True) -> None:
        import time
        import tkinter as tk

        from PIL import ImageTk

        from neo.audio import levels
        from neo.ui.render import OrbRenderer

        self._time = time.monotonic
        self._levels = levels
        self.size = size
        self.renderer = OrbRenderer(size, bg=bg, hud=hud)
        self.canvas = tk.Canvas(master, width=size, height=size, bg=bg,
                                highlightthickness=0, borderwidth=0)
        self._state = self._prev = "starting"
        self._t0 = self._changed = self._time()
        self._core_r = appearance("starting", 0.0).core
        self._level = 0.0
        self._photo = ImageTk.PhotoImage(self.renderer.frame("starting", 0.0, self._core_r))
        self.canvas.create_image(size // 2, size // 2, image=self._photo)
        self.canvas.after(FPS_MS, self._tick)

    @property
    def state(self) -> str:
        return self._state

    def set_state(self, name: str) -> None:
        """Cambia el estado; la animación hace fundido desde el anterior."""
        if name not in theme.STATE_COLORS:
            name = theme.DEFAULT_STATE
        if name == self._state:
            return
        self._prev, self._state = self._state, name
        self._changed = self._time()
        self._t0 = self._time()

    def _tick(self) -> None:
        try:
            if self.canvas.winfo_viewable():
                self._draw()
        except Exception:  # noqa: BLE001  (la ventana se cerró a mitad de frame)
            return
        self.canvas.after(FPS_MS, self._tick)

    def _draw(self) -> None:
        now = self._time()
        t = now - self._t0
        a = appearance(self._state, t)
        self._core_r += (a.core - self._core_r) * _EASE
        target = self._levels.current() if self._state in ("listening", "speaking") else 0.0
        self._level += (target - self._level) * (0.5 if target > self._level else 0.15)

        kw = dict(arc=a.arc, arc_extent=a.arc_extent, rings=a.rings)
        r = self.renderer
        light = r.light(self._state, now, self._core_r, self._level, **kw)
        fade = (now - self._changed) / _FADE_S
        if fade < 1.0:
            p = appearance(self._prev, t)
            old = r.light(self._prev, now, self._core_r, self._level, arc=p.arc,
                          arc_extent=p.arc_extent, rings=p.rings)
            light = old + (light - old) * fade
        rgb = r.compose(light)
        from PIL import Image

        self._photo.paste(Image.fromarray((rgb * 255 + 0.5).astype("uint8"), "RGB"))
