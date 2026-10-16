"""Icono de bandeja de NEO (pystray)."""
from __future__ import annotations

from collections.abc import Callable

import pystray
from PIL import Image, ImageDraw

from neo.paths import BASE_DIR
from neo.ui import theme

_PURPLE = (189, 147, 249)


def _icon_image() -> Image.Image:
    try:
        return Image.open(BASE_DIR / "neo.ico").convert("RGBA")
    except Exception:  # noqa: BLE001
        image = Image.new("RGB", (64, 64), theme.BG)
        draw = ImageDraw.Draw(image)
        draw.ellipse((8, 8, 56, 56), outline=_PURPLE, width=4)
        draw.text((24, 22), "N", fill=_PURPLE)
        return image


def build_tray(*, on_toggle: Callable[[], None], on_pause: Callable[[], None],
               is_paused: Callable[[], bool], on_overlay: Callable[[], None],
               overlay_visible: Callable[[], bool], on_quit: Callable[[], None]) -> pystray.Icon:
    menu = pystray.Menu(
        pystray.MenuItem("Mostrar / Ocultar", lambda: on_toggle(), default=True),
        pystray.MenuItem("Pausar escucha", lambda: on_pause(), checked=lambda _i: is_paused()),
        pystray.MenuItem("Overlay", lambda: on_overlay(), checked=lambda _i: overlay_visible()),
        pystray.MenuItem("Salir", lambda: on_quit()),
    )
    return pystray.Icon("neo", _icon_image(), "NEO", menu)
