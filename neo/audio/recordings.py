"""Audios de las órdenes dirigidas a NEO, en esta PC, para medir con la voz real de Mr. C.

Se borran solos a los ``KEEP_AUDIO_DAYS`` días. Lo que no empieza por "Neo" no se guarda.
"""
from __future__ import annotations

import time
import wave
from pathlib import Path

import numpy as np

from neo import config


def path(turn: int) -> Path:
    return Path(config.AUDIO_DIR) / f"{turn}.wav"


def save(turn: int, audio: np.ndarray) -> None:
    if config.KEEP_AUDIO_DAYS <= 0:
        return
    target = path(turn)
    target.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(target), "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(config.SAMPLE_RATE)
        out.writeframes((np.clip(audio, -1, 1) * 32767).astype(np.int16).tobytes())


def clean() -> int:
    """Borra los vencidos; con ``KEEP_AUDIO_DAYS=0``, todos. Devuelve cuántos."""
    folder, gone = Path(config.AUDIO_DIR), 0
    limit = time.time() - max(0, config.KEEP_AUDIO_DAYS) * 86400
    for file in folder.glob("*.wav") if folder.is_dir() else ():
        if file.stem.isdigit() and file.stat().st_mtime <= limit:
            file.unlink(missing_ok=True)
            gone += 1
    return gone
