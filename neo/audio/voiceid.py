from __future__ import annotations

import logging
from pathlib import Path

import numpy as np

from neo import config

log = logging.getLogger("neo.voiceid")

_ENCODER = None  # VoiceEncoder perezoso (carga torch: pesado)
_PROFILE: np.ndarray | None = None
_PROFILE_LOADED = False


def _encoder():
    global _ENCODER
    if _ENCODER is None:
        from resemblyzer import VoiceEncoder

        _ENCODER = VoiceEncoder(verbose=False)
    return _ENCODER


def _embed(audio: np.ndarray) -> np.ndarray | None:
    """Embedding de voz de un audio float32 mono a 16 kHz."""
    try:
        from resemblyzer import preprocess_wav

        wav = preprocess_wav(audio.astype(np.float32), source_sr=config.SAMPLE_RATE)
        if wav.size == 0:
            return None
        return _encoder().embed_utterance(wav)
    except Exception:  # noqa: BLE001
        log.exception("Error calculando el embedding de voz")
        return None


def _profile() -> np.ndarray | None:
    global _PROFILE, _PROFILE_LOADED
    if _PROFILE_LOADED:
        return _PROFILE
    _PROFILE_LOADED = True
    path = Path(config.VOICEID_PROFILE)
    if path.exists():
        try:
            _PROFILE = np.load(path)
        except Exception:  # noqa: BLE001
            log.exception("No pude cargar el perfil de voz")
            _PROFILE = None
    return _PROFILE


def has_profile() -> bool:
    return _profile() is not None


def enroll(samples: list[np.ndarray]) -> bool:
    """Promedia los embeddings de varias muestras y guarda el perfil."""
    global _PROFILE, _PROFILE_LOADED
    embeds = [e for e in (_embed(s) for s in samples) if e is not None]
    if not embeds:
        return False
    profile = np.mean(embeds, axis=0)
    profile /= np.linalg.norm(profile) + 1e-9
    try:
        np.save(config.VOICEID_PROFILE, profile)
    except Exception:  # noqa: BLE001
        log.exception("No pude guardar el perfil de voz")
        return False
    _PROFILE = profile
    _PROFILE_LOADED = True
    return True


def score(audio: np.ndarray) -> float | None:
    """Similitud coseno [0..1] del audio contra el perfil. None si no se puede."""
    prof = _profile()
    if prof is None:
        return None
    emb = _embed(audio)
    if emb is None:
        return None
    emb = emb / (np.linalg.norm(emb) + 1e-9)
    return float(np.dot(emb, prof))


def is_owner(audio: np.ndarray) -> bool:
    """¿La voz es de Mr. C? Sin perfil, respeta VOICEID_FAIL_OPEN."""
    if not config.VOICEID_ENABLED:
        return True
    s = score(audio)
    if s is None:
        return config.VOICEID_FAIL_OPEN
    return s >= config.VOICEID_THRESHOLD


def reset() -> None:
    """Olvida el perfil cacheado (tests / re-enrolamiento)."""
    global _PROFILE, _PROFILE_LOADED
    _PROFILE, _PROFILE_LOADED = None, False
