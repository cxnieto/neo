"""Icono de bandeja de NEO (pystray). El color del icono sigue al estado del orbe."""
from __future__ import annotations

from collections.abc import Callable
from functools import lru_cache

import pystray
from PIL import Image

from neo.ui import theme
from neo.ui.render import brand_mark

# Estados que cambian el icono; el resto usa la marca normal.
_TRAY_STATES = {"listening", "thinking", "speaking", "awaiting", "paused", "error"}


@lru_cache(maxsize=16)
def icon_for(state: str) -> Image.Image:
    return brand_mark(64, state if state in _TRAY_STATES else "idle")


def tooltip(state: str) -> str:
    return f"NEO · {theme.state_label(state)}"


def build_tray(*, on_toggle: Callable[[], None], on_pause: Callable[[], None],
               is_paused: Callable[[], bool], on_overlay: Callable[[], None],
               overlay_visible: Callable[[], bool], on_panel: Callable[[], None], on_palette: Callable[[], None],
               on_quit: Callable[[], None]) -> pystray.Icon:
    menu = pystray.Menu(
        pystray.MenuItem("Mostrar / Ocultar", lambda: on_toggle(), default=True),
        pystray.MenuItem("Abrir la paleta", lambda: on_palette()),
        pystray.MenuItem("Abrir el panel", lambda: on_panel()),
        pystray.MenuItem("Pausar escucha", lambda: on_pause(), checked=lambda _i: is_paused()),
        pystray.MenuItem("Overlay", lambda: on_overlay(), checked=lambda _i: overlay_visible()),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Salir", lambda: on_quit()),
    )
    return pystray.Icon("neo", icon_for("idle"), tooltip("starting"), menu)


def set_state(icon: pystray.Icon, state: str) -> None:
    """Actualiza icono y tooltip; tolera que la bandeja aún no esté lista."""
    try:
        icon.icon = icon_for(state)
        icon.title = tooltip(state)
    except Exception:  # noqa: BLE001
        pass
