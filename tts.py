from __future__ import annotations

import asyncio
import io

import av
import edge_tts
import numpy as np
import sounddevice as sd

import config


class Speaker:
    def __init__(self) -> None:
        self.enabled = config.TTS_ENABLED
        self.voice = config.TTS_VOICE
        self.rate = config.TTS_RATE

    def say(self, text: str) -> None:
        if not self.enabled or not text:
            return
        try:
            mp3 = asyncio.run(self._synthesize(text))
            audio, rate = self._decode(mp3)
            if audio.size:
                sd.play(audio, rate)
                sd.wait()
        except Exception as exc:  # noqa: BLE001
            print(f"[TTS] error: {exc}")

    async def _synthesize(self, text: str) -> bytes:
        communicate = edge_tts.Communicate(text, self.voice, rate=self.rate)
        buf = bytearray()
        async for chunk in communicate.stream():
            if chunk["type"] == "audio":
                buf.extend(chunk["data"])
        return bytes(buf)

    @staticmethod
    def _decode(mp3_bytes: bytes) -> tuple[np.ndarray, int]:
        container = av.open(io.BytesIO(mp3_bytes))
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
