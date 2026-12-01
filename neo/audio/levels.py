"""Nivel de audio en vivo (micrófono y voz de NEO) para animar el orbe.

Los hilos de audio escriben, la GUI lee. Un float por canal: asignar un float es
atómico en CPython, así que no hace falta lock. Valores en [0, 1].
"""
from __future__ import annotations

import time

import numpy as np

_FULL_SCALE_DB = 50.0  # rango dinámico útil: de -50 dBFS (silencio) a 0 dBFS

mic = 0.0
out = 0.0
_mic_at = 0.0
_out_at = 0.0


def rms_level(pcm: np.ndarray) -> float:
    """RMS de un bloque int16 o float en escala perceptual [0, 1]."""
    if pcm.size == 0:
        return 0.0
    x = pcm.astype(np.float32)
    if pcm.dtype == np.int16:
        x /= 32768.0
    rms = float(np.sqrt(np.mean(x * x)))
    if rms <= 1e-6:
        return 0.0
    db = 20.0 * np.log10(rms)
    return float(np.clip((db + _FULL_SCALE_DB) / _FULL_SCALE_DB, 0.0, 1.0))


def set_mic(pcm: np.ndarray) -> None:
    global mic, _mic_at
    mic, _mic_at = rms_level(pcm), time.monotonic()


def set_out(pcm: np.ndarray) -> None:
    global out, _out_at
    out, _out_at = rms_level(pcm), time.monotonic()


def current(max_age: float = 0.25) -> float:
    """Nivel más fuerte reciente; un canal sin datos frescos cuenta como silencio."""
    now = time.monotonic()
    m = mic if now - _mic_at < max_age else 0.0
    o = out if now - _out_at < max_age else 0.0
    return max(m, o)
