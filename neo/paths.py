"""Rutas de datos de NEO.

Los datos del usuario (.env, piper/, voices/, *.db, logs, personality.json) viven en
la raíz del proyecto, no dentro del paquete. Empaquetado con PyInstaller viven junto
al .exe, porque ``__file__`` apunta al bundle interno.
"""
from __future__ import annotations

import sys
from pathlib import Path

if getattr(sys, "frozen", False):
    BASE_DIR = Path(sys.executable).parent
else:
    BASE_DIR = Path(__file__).resolve().parent.parent
