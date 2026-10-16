from __future__ import annotations

import json
import logging
import subprocess
import time
from pathlib import Path

import numpy as np
import sounddevice as sd

from neo import config

log = logging.getLogger("neo.tts")


class Speaker:
    """Voz de salida. Por defecto Piper (neural, 100% local). Respaldo: edge-tts."""

    def __init__(self) -> None:
        self.enabled = config.TTS_ENABLED
        self.engine = config.TTS_ENGINE
        self._sample_rate = 22050

        self._end = 0.0  # instante (monotonic) en que termina la reproducción async

        if self.engine == "piper":
            self._piper = Path(config.PIPER_EXE)
            self._voice = Path(config.PIPER_VOICE)
            if not self._piper.exists() or not self._voice.exists():
                log.warning("Piper no encontrado; uso edge-tts como respaldo.")
                self.engine = "edge"
            else:
                self._sample_rate = self._read_sample_rate()

    def _read_sample_rate(self) -> int:
        try:
            meta = json.loads(Path(f"{self._voice}.json").read_text(encoding="utf-8"))
            return int(meta["audio"]["sample_rate"])
        except Exception:  # noqa: BLE001
            return 22050

    def _render(self, text: str) -> tuple[np.ndarray, int]:
        """Sintetiza el texto a PCM (sin reproducir)."""
        if self.engine == "piper":
            return self._piper_pcm(text), self._sample_rate
        return self._edge_pcm(text)

    def say(self, text: str) -> None:
        """Reproduce y espera a terminar (bloqueante)."""
        if not self.enabled or not text.strip():
            return
        try:
            audio, rate = self._render(text)
            if audio.size:
                sd.play(audio, rate)
                sd.wait()
        except Exception:  # noqa: BLE001
            log.exception("Error al sintetizar/reproducir voz")

    def play_async(self, text: str) -> None:
        """Reproduce sin bloquear (para permitir barge-in). Usa is_playing/stop."""
        self._end = 0.0
        if not self.enabled or not text.strip():
            return
        try:
            audio, rate = self._render(text)
            if audio.size:
                sd.play(audio, rate)
                self._end = time.monotonic() + len(audio) / float(rate)
        except Exception:  # noqa: BLE001
            log.exception("Error al sintetizar/reproducir voz")

    def is_playing(self) -> bool:
        return time.monotonic() < self._end

    def stop(self) -> None:
        self._end = 0.0
        try:
            sd.stop()
        except Exception:  # noqa: BLE001
            pass

    def close(self) -> None:
        self.stop()

    # ---------- Piper (local) ----------
    def _piper_pcm(self, text: str) -> np.ndarray:
        proc = subprocess.run(
            [str(self._piper), "--model", str(self._voice), "--output-raw"],
            input=text.encode("utf-8"),
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=30,
        )
        return np.frombuffer(proc.stdout, dtype=np.int16)

    # ---------- edge-tts (nube, respaldo) ----------
    def _edge_pcm(self, text: str) -> tuple[np.ndarray, int]:
        import asyncio
        import io

        import av
        import edge_tts

        async def synth() -> bytes:
            communicate = edge_tts.Communicate(text, config.TTS_VOICE, rate=config.TTS_RATE)
            buf = bytearray()
            async for chunk in communicate.stream():
                if chunk["type"] == "audio":
                    buf.extend(chunk["data"])
            return bytes(buf)

        mp3 = asyncio.run(asyncio.wait_for(synth(), timeout=15))
        container = av.open(io.BytesIO(mp3))
        stream = container.streams.audio[0]
        rate = stream.rate
        resampler = av.audio.resampler.AudioResampler(format="flt", layout="mono", rate=rate)
        chunks: list[np.ndarray] = []
        for frame in container.decode(stream):
            for resampled in resampler.resample(frame):
                chunks.append(resampled.to_ndarray().reshape(-1))
        container.close()
        if not chunks:
            return np.zeros(0, dtype=np.float32), rate
        return np.concatenate(chunks).astype(np.float32), rate
