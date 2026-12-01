"""Render del orbe y de la marca de NEO con numpy + Pillow (sin Tk).

El orbe se dibuja como luz emisiva sobre fondo oscuro:
  halo → 3 lóbulos de color que orbitan (núcleo "líquido" estilo Siri) → brillo
  especular → HUD estilo JARVIS (anillo con marcas, segmentos, barrido) → arco de
  carga y ondas según el estado.
Todo es vectorizado: ~3 ms por frame a 240 px. Es puro, así que se prueba sin pantalla.
"""
from __future__ import annotations

import math
from functools import lru_cache

import numpy as np
from PIL import Image

from neo.ui import theme

_TAU = 2 * math.pi


def _rgb(color: str) -> np.ndarray:
    return np.array(theme.hex_rgb(color), dtype=np.float32) / 255.0


def _smooth(edge0: float | np.ndarray, edge1: float | np.ndarray, x: np.ndarray) -> np.ndarray:
    t = np.clip((x - edge0) / (edge1 - edge0), 0.0, 1.0)
    return t * t * (3 - 2 * t)


def _line(r: np.ndarray, radius: float, width: float) -> np.ndarray:
    """Anillo antialiased de `width` (unidades normalizadas) centrado en `radius`."""
    return np.exp(-(((r - radius) / width) ** 2))


def _ang_dist(a: np.ndarray, b: float) -> np.ndarray:
    """Distancia angular con signo en (-pi, pi]."""
    return (a - b + math.pi) % _TAU - math.pi


@lru_cache(maxsize=8)
def _ticks(size: int, px: float) -> np.ndarray:
    """Marcas del HUD cada 6° (una larga cada 30°). Estáticas: se cachean por tamaño."""
    _, _, r, th = _grid(size)
    pos = (th / _TAU * 60) % 1.0
    tick = _smooth(0.14, 0.05, np.abs(pos - 0.5))
    major = ((np.floor(th / _TAU * 60) % 5) == 0).astype(np.float32)
    inner = 0.905 - 0.025 * major
    band = _smooth(inner - px, inner + px, r) * _smooth(0.94 + px, 0.94 - px, r)
    return (tick * band * (0.7 + 0.6 * major)).astype(np.float32)


@lru_cache(maxsize=8)
def _grid(size: int) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    c = (size - 1) / 2
    ys, xs = np.mgrid[0:size, 0:size].astype(np.float32)
    ux, uy = (xs - c) / (size / 2), (ys - c) / (size / 2)
    return ux, uy, np.hypot(ux, uy), np.arctan2(-uy, ux)


class OrbRenderer:
    """Genera frames del orbe. ``frame()`` devuelve una imagen RGB lista para Tk."""

    def __init__(self, size: int, bg: str = theme.BG, hud: bool = True) -> None:
        self.size = size
        self.bg = _rgb(bg)
        self.hud = hud
        self.px = 2.0 / size  # un píxel en unidades normalizadas

    def light(self, state: str, t: float, core: float, level: float = 0.0,
              arc: float | None = None, arc_extent: float = 90.0,
              rings: list | tuple = ()) -> np.ndarray:
        """Luz emitida (H×W×3, sin acotar) para un estado y un instante."""
        ux, uy, r, th = _grid(self.size)
        c1, c2, c3 = (_rgb(c) for c in theme.state_gradient(state))
        energy = min(1.0, theme.state_energy(state) + 0.6 * level)
        rc = (0.20 + 0.30 * core) * (1.0 + 0.14 * level)  # radio del núcleo
        # Esfera de borde nítido que ondula con la energía.
        wobble = 0.045 * energy * (np.sin(3 * th + t * 1.9) + 0.6 * np.sin(5 * th - t * 2.7)
                                   + 0.4 * np.sin(2 * th + t * 1.1))
        edge_r = rc * (1.0 + wobble)
        sphere = _smooth(edge_r + self.px * 1.2, edge_r - self.px * 1.2, r)

        # Color interior: 3 corrientes que orbitan y se mezclan (estilo Siri).
        weights = []
        for k in range(3):
            phase = t * (0.5 + 0.22 * k) * (0.6 + energy) + k * _TAU / 3
            cx, cy = rc * 0.55 * math.cos(phase), rc * 0.55 * math.sin(phase)
            weights.append(np.exp(-((ux - cx) ** 2 + (uy - cy) ** 2) / (rc * 0.75) ** 2) + 0.05)
        total = weights[0] * 1.3 + weights[1] + weights[2]
        inner = (c1 * (weights[0] * 1.3)[..., None] + c2 * weights[1][..., None]
                 + c3 * weights[2][..., None]) / total[..., None]

        # Sombreado esférico: centro brillante, borde más profundo, luz arriba-izquierda.
        depth = np.clip(r / np.maximum(edge_r, 1e-3), 0, 1)
        shade = 0.55 + 0.5 * (1 - depth ** 2)
        hx, hy = ux + rc * 0.32, uy + rc * 0.36
        spec = 0.5 * np.exp(-(hx * hx + hy * hy) / (rc * 0.26) ** 2)
        rim = 0.35 * _smooth(0.78, 1.0, depth)
        body = inner * (shade + rim)[..., None] + spec[..., None]
        light = body * (sphere * (0.75 + 0.35 * energy))[..., None]

        # Halo exterior que se apaga antes del borde del lienzo (sin bordes cuadrados).
        outside = np.clip(r - edge_r, 0, None)
        reach = rc * (0.45 + 0.7 * energy)
        halo = (0.12 + 0.26 * energy) * np.exp(-((outside / reach) ** 2) * 2.2) * (1 - sphere)
        halo *= _smooth(1.0, 0.8, r)
        light += halo[..., None] * c1

        if self.hud:
            light += self._hud(r, th, t, energy, c1)

        # Arco de carga tipo cometa (transcribiendo / pensando).
        if arc is not None:
            head = math.radians(arc + arc_extent)
            behind = (head - th) % _TAU
            tail = np.where(behind < math.radians(arc_extent),
                            np.exp(-3.0 * behind / math.radians(arc_extent)), 0.0)
            band = _line(r, 0.86, self.px * 2.2)
            light += (band * tail * 1.25)[..., None] * c1

        # Ondas: anillos que salen del núcleo (hablando) o anillo fijo (pausa).
        for ring in rings:
            rr = rc + (0.94 - rc) * ring.radius
            light += (_line(r, rr, self.px * 1.6) * ring.alpha * 0.75)[..., None] * c1
        return light

    def _hud(self, r: np.ndarray, th: np.ndarray, t: float, energy: float,
             color: np.ndarray) -> np.ndarray:
        dim = 0.10 + 0.22 * energy
        sweep = 0.35 + 0.65 * np.exp(-(_ang_dist(th, t * 0.9) ** 2) / 0.35)

        ring = _line(r, 0.955, self.px * 0.9) * dim * sweep

        ticks = _ticks(self.size, self.px) * (dim * sweep)

        # Tres segmentos de 70° que giran en sentido contrario.
        seg_pos = ((th - (-t * 0.35)) % (_TAU / 3)) / (_TAU / 3)
        seg = _smooth(0.0, 0.03, seg_pos) * _smooth(0.66, 0.62, seg_pos)
        segments = _line(r, 0.80, self.px * 1.2) * seg * dim * 0.8

        total = ring + ticks + segments
        return total[..., None] * color

    def compose(self, light: np.ndarray) -> np.ndarray:
        """Luz → RGB 0..1 sobre el fondo, con tonemap suave (los picos tiran a blanco)."""
        mapped = 1.0 - np.exp(-light * 1.35)
        return self.bg + (1.0 - self.bg) * mapped

    def frame(self, state: str, t: float, core: float, level: float = 0.0, **kw) -> Image.Image:
        rgb = self.compose(self.light(state, t, core, level, **kw))
        return Image.fromarray((rgb * 255 + 0.5).astype(np.uint8), "RGB")

    def frame_rgba(self, state: str, t: float, core: float, level: float = 0.0,
                   **kw) -> Image.Image:
        """Versión con fondo transparente (iconos, assets del README)."""
        mapped = 1.0 - np.exp(-self.light(state, t, core, level, **kw) * 1.35)
        alpha = np.clip(mapped.max(axis=2) * 1.15, 0.0, 1.0)
        rgb = np.where(alpha[..., None] > 1e-4, mapped / np.maximum(alpha[..., None], 1e-4), 0)
        out = np.concatenate([np.clip(rgb, 0, 1), alpha[..., None]], axis=2)
        return Image.fromarray((out * 255 + 0.5).astype(np.uint8), "RGBA")


def brand_mark(size: int, state: str = "idle") -> Image.Image:
    """Logo de NEO: núcleo iridiscente dentro de una órbita abierta. RGBA cuadrado.

    Se dibuja a 4× y se reduce, así queda nítido desde 16 px (bandeja) hasta 1024 px.
    """
    big = min(1024, size * 4)
    ux, uy, r, th = _grid(big)
    c1, c2, c3 = (_rgb(c) for c in theme.state_gradient(state))

    # Núcleo: gradiente diagonal de 3 colores + sombreado esférico.
    g = np.clip((ux - uy + 1.2) / 2.4, 0, 1)[..., None]
    base = np.where(g < 0.5, c2 + (c1 - c2) * (g / 0.5), c1 + (c3 - c1) * ((g - 0.5) / 0.5))
    shade = np.clip(1.15 - 0.55 * np.hypot(ux + 0.18, uy + 0.2) / 0.56, 0.55, 1.15)[..., None]
    core_a = _smooth(0.565, 0.545, r)
    spec = (0.55 * np.exp(-((ux + 0.17) ** 2 + (uy + 0.2) ** 2) / 0.012))[..., None]
    core_rgb = np.clip(base * shade + spec, 0, 1)

    # Órbita: anillo grueso con un hueco a 45° y un "satélite" en el borde del hueco.
    gap = np.abs(_ang_dist(th, math.radians(45))) > math.radians(26)
    orbit_a = _smooth(0.045, 0.025, np.abs(r - 0.82)) * gap
    sat_x, sat_y = 0.82 * math.cos(math.radians(71)), -0.82 * math.sin(math.radians(71))
    sat_a = _smooth(0.095, 0.075, np.hypot(ux - sat_x, uy - sat_y))
    ring_a = np.maximum(orbit_a, sat_a)
    ring_rgb = np.broadcast_to(c3 + (c2 - c3) * np.clip((uy[..., None] + 1) / 2, 0, 1), base.shape)

    alpha = np.maximum(core_a, ring_a)
    rgb = np.where(core_a[..., None] >= ring_a[..., None], core_rgb, ring_rgb)
    out = np.concatenate([rgb, alpha[..., None]], axis=2)
    img = Image.fromarray((np.clip(out, 0, 1) * 255 + 0.5).astype(np.uint8), "RGBA")
    return img.resize((size, size), Image.LANCZOS) if big != size else img
