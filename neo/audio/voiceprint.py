"""La huella de voz de resemblyzer (Apache 2.0), con los mismos pesos y solo numpy.

El original necesita PyTorch, librosa y scipy, más de 700 MB, para una red de 1.4 millones de
parámetros que NEO usa al confirmar una acción delicada. ``tools/convert_voiceprint.py`` saca
los pesos y comprueba que las huellas coinciden con las del original.
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import numpy as np
import webrtcvad

RATE, WINDOW, STEP, PARTIAL = 16000, 400, 160, 160
VAD_WINDOW = 480
WEIGHTS = Path(__file__).resolve().parent.parent / "data" / "voiceprint.npz"


@lru_cache(maxsize=1)
def _weights() -> dict[str, np.ndarray]:
    with np.load(WEIGHTS) as data:
        return {k: data[k] for k in data.files}


def _sigmoid(x: np.ndarray) -> np.ndarray:
    return 1 / (1 + np.exp(-np.clip(x, -60, 60)))


def _network(x: np.ndarray) -> np.ndarray:
    """LSTM de 3 capas + lineal + ReLU, normalizado. ``x``: (lote, tiempo, 40)."""
    w = _weights()
    for layer in range(3):
        wi, wh = w[f"weight_ih_l{layer}"].T, w[f"weight_hh_l{layer}"].T
        bias = w[f"bias_ih_l{layer}"] + w[f"bias_hh_l{layer}"]
        h = c = np.zeros((len(x), wh.shape[0]), np.float32)
        out = np.empty((*x.shape[:2], wh.shape[0]), np.float32)
        given = x @ wi + bias
        for t in range(x.shape[1]):
            i, f, g, o = np.split(given[:, t] + h @ wh, 4, axis=1)
            c = _sigmoid(f) * c + _sigmoid(i) * np.tanh(g)
            h = _sigmoid(o) * np.tanh(c)
            out[:, t] = h
        x = out
    raw = np.maximum(h @ w["linear_weight"].T + w["linear_bias"], 0)
    return raw / np.linalg.norm(raw, axis=1, keepdims=True)


def mel(wav: np.ndarray) -> np.ndarray:
    padded = np.pad(wav, WINDOW // 2)
    frames = np.lib.stride_tricks.sliding_window_view(padded, WINDOW)[::STEP]
    hann = 0.5 - 0.5 * np.cos(2 * np.pi * np.arange(WINDOW) / WINDOW)
    power = np.abs(np.fft.rfft(frames * hann, axis=1)) ** 2
    return (power @ _weights()["mel"].T).astype(np.float32)


def prepare(wav: np.ndarray) -> np.ndarray:
    """Sube el volumen a -30 dBFS si está bajo y acorta los silencios largos."""
    loud = np.sqrt(np.mean((wav * 32767.0) ** 2)) / 32767
    if loud <= 0:
        return wav[:0]
    wav = wav * max(1.0, 10 ** (-30 / 20) / loud)
    wav = wav[:len(wav) - len(wav) % VAD_WINDOW]
    pcm = np.round(wav * 32767).astype(np.int16)
    vad = webrtcvad.Vad(3)
    voiced = np.array([vad.is_speech(pcm[i:i + VAD_WINDOW].tobytes(), RATE)
                       for i in range(0, len(pcm), VAD_WINDOW)], dtype=float)
    if not voiced.size:
        return wav[:0]
    smooth = np.convolve(np.concatenate([np.zeros(3), voiced, np.zeros(4)]), np.ones(8) / 8, "valid")
    keep = np.convolve(np.round(smooth), np.ones(7), "same") > 0
    return wav[np.repeat(keep, VAD_WINDOW)]


def embed(audio: np.ndarray) -> np.ndarray | None:
    """Huella de 256 números de un audio mono a 16 kHz, o None si no hay voz."""
    wav = prepare(audio.astype(np.float32))
    if not wav.size:
        return None
    step = round(RATE / 1.3 / STEP)
    frames = int(np.ceil((len(wav) + 1) / STEP))
    starts = list(range(0, max(1, frames - PARTIAL + step + 1), step))
    if len(starts) > 1 and (len(wav) - starts[-1] * STEP) / (PARTIAL * STEP) < 0.75:
        starts.pop()
    wav = np.pad(wav, (0, max(0, (starts[-1] + PARTIAL) * STEP - len(wav))))
    spectrum = mel(wav)
    mean = _network(np.stack([spectrum[s:s + PARTIAL] for s in starts])).mean(axis=0)
    return mean / np.linalg.norm(mean)
