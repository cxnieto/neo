from __future__ import annotations

import collections
import threading
from collections.abc import Callable

import numpy as np
import webrtcvad

from neo import config
from neo.audio import levels


class Listener:
    """Escucha continua. Detecta turnos de voz con VAD y entrega cada turno completo."""

    def __init__(self, on_utterance: Callable[[np.ndarray], None]) -> None:
        self.on_utterance = on_utterance
        self.sample_rate = config.SAMPLE_RATE
        self.frame_len = int(self.sample_rate * config.FRAME_MS / 1000)
        self.vad = webrtcvad.Vad(config.VAD_AGGRESSIVENESS)

        self._paused = threading.Event()
        self._stream = None

        self._triggered = False
        self._voiced: list[np.ndarray] = []
        self._preroll: collections.deque[np.ndarray] = collections.deque(
            maxlen=max(1, config.PREROLL_MS // config.FRAME_MS)
        )
        self._speech_run = 0
        self._silence_run = 0

        self._silence_limit = max(1, config.SILENCE_MS // config.FRAME_MS)
        self._min_frames = max(1, config.MIN_SPEECH_MS // config.FRAME_MS)
        self._max_frames = max(1, config.MAX_UTTERANCE_MS // config.FRAME_MS)

    def start(self) -> None:
        import sounddevice as sd

        self._stream = sd.InputStream(
            samplerate=self.sample_rate, channels=1, dtype="int16",
            blocksize=self.frame_len, callback=self._callback,
        )
        self._stream.start()

    @property
    def paused(self) -> bool:
        return self._paused.is_set()

    def pause(self) -> None:
        self._paused.set()
        self._reset()

    def resume(self) -> None:
        self._paused.clear()

    def stop(self) -> None:
        if self._stream is not None:
            self._stream.stop()
            self._stream.close()
            self._stream = None

    def _reset(self) -> None:
        self._triggered = False
        self._voiced = []
        self._preroll.clear()
        self._speech_run = 0
        self._silence_run = 0

    def _callback(self, indata, _frames, _time, _status) -> None:
        if self._paused.is_set():
            return
        frame = indata[:, 0].copy()
        if len(frame) != self.frame_len:
            return
        levels.set_mic(frame)

        is_speech = self.vad.is_speech(frame.tobytes(), self.sample_rate)

        if not self._triggered:
            self._preroll.append(frame)
            if is_speech:
                self._speech_run += 1
                if self._speech_run >= 3:
                    self._triggered = True
                    self._voiced = list(self._preroll)
                    self._silence_run = 0
            else:
                self._speech_run = 0
            return

        self._voiced.append(frame)
        if is_speech:
            self._silence_run = 0
        else:
            self._silence_run += 1

        if self._silence_run >= self._silence_limit or len(self._voiced) >= self._max_frames:
            captured = self._voiced
            self._triggered = False
            self._voiced = []
            self._speech_run = 0
            self._silence_run = 0
            if len(captured) >= self._min_frames:
                audio_i16 = np.concatenate(captured)
                audio_f32 = audio_i16.astype(np.float32) / 32768.0
                self.on_utterance(audio_f32)
