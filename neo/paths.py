"""Rutas de NEO.

``BASE_DIR`` es el programa (código o archivos que trae el .exe). ``DATA_DIR`` son los datos del
usuario (.env, bases, voces, logs): en desarrollo es la raíz del proyecto; instalado es
``%LOCALAPPDATA%\\NEO``, para que actualizar o desinstalar no los borre.
"""
from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

FROZEN = bool(getattr(sys, "frozen", False))
BASE_DIR = Path(sys._MEIPASS) if FROZEN else Path(__file__).resolve().parent.parent
_MOVE = (".env", "personality.json", "memory.db", "learning.db", "conversation.db", "reminders.db",
         "voiceprint.npy")


def _data_dir() -> Path:
    if chosen := os.environ.get("NEO_DATA"):
        return Path(chosen)
    if FROZEN:
        return Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "NEO"
    return BASE_DIR


DATA_DIR = _data_dir()


def prepare() -> None:
    """Crea la carpeta de datos y trae los de una versión que los guardaba junto al .exe."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    if not FROZEN:
        return
    for name in _MOVE:
        old, new = Path(sys.executable).parent / name, DATA_DIR / name
        if old.exists() and not new.exists():
            shutil.copy2(old, new)


prepare()
