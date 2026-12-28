"""Atajo global de Windows. Un hilo propio, porque RegisterHotKey avisa al hilo que lo registró."""
from __future__ import annotations

import logging
import sys
import threading
from collections.abc import Callable

log = logging.getLogger("neo.hotkey")

_MODIFIERS = {"alt": 1, "ctrl": 2, "shift": 4, "win": 8}
_KEYS = {"space": 0x20, "enter": 0x0D, "tab": 0x09} | {f"f{i}": 0x6F + i for i in range(1, 13)}
_NO_REPEAT, _WM_HOTKEY = 0x4000, 0x0312


def parse(text: str) -> tuple[int, int]:
    """"ctrl+alt+space" -> (modificadores, tecla). ValueError si no se entiende."""
    *mods, key = [p.strip().lower() for p in text.split("+")]
    if not mods or any(m not in _MODIFIERS for m in mods):
        raise ValueError(f"atajo desconocido: {text}")
    if len(key) == 1 and key.isascii() and key.isalnum():
        return sum(_MODIFIERS[m] for m in set(mods)), ord(key.upper())
    if key not in _KEYS:
        raise ValueError(f"tecla desconocida: {key}")
    return sum(_MODIFIERS[m] for m in set(mods)), _KEYS[key]


def listen(text: str, pressed: Callable[[], None]) -> None:
    """Llama a ``pressed`` desde otro hilo. Si otro programa ya usa el atajo, NEO sigue sin él."""
    if sys.platform != "win32" or not text:
        return
    try:
        mods, key = parse(text)
    except ValueError as why:
        log.warning("%s; la paleta queda sin atajo", why)
        return

    def loop() -> None:
        import ctypes
        from ctypes import wintypes

        user = ctypes.WinDLL("user32", use_last_error=True)
        if not user.RegisterHotKey(None, 1, mods | _NO_REPEAT, key):
            log.warning("%s ya lo usa otro programa; cambia PALETTE_HOTKEY", text)
            return
        message = wintypes.MSG()
        while user.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
            if message.message == _WM_HOTKEY:
                pressed()

    threading.Thread(target=loop, name="neo-hotkey", daemon=True).start()
