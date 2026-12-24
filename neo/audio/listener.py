from __future__ import annotations

import collections
import threading
import time
from collections.abc import Callable

import numpy as np
import webrtcvad

from neo import config
from neo.audio import levels


class Utterance:
    """Un turno de voz que se entrega antes de saber si Mr. C terminó.

    Llega con ``EARLY_SILENCE_MS`` de silencio y acaba de una de dos formas: ``finish`` (el
    silencio llegó a ``SILENCE_MS``) o ``cancel`` (siguió hablando; vendrá otro turno con el
    audio completo). ``claim`` lo hace definitivo antes de tiempo. Gana el primero que llega.
    """

    def __init__(self, audio: np.ndarray, ended_at: float | None = None, finished: bool = False) -> None:
        self.audio = audio
        self.ended_at = time.perf_counter() if ended_at is None else ended_at
        self._cv = threading.Condition()
        self._state = "closed" if finished else "open"

    def _settle(self, state: str) -> bool:
        with self._cv:
            if self._state == "open":
                self._state = state
                self._cv.notify_all()
            return self._state == state or (state == "claimed" and self._state == "closed")

    def finish(self) -> None:
        self._settle("closed")

    def cancel(self) -> bool:
        """True si se canceló; False si NEO ya actuó sobre él."""
        return self._settle("cancelled")

    def claim(self) -> bool:
        """True si NEO puede actuar ya, sin esperar el silencio completo."""
        return self._settle("claimed")

    @property
    def cancelled(self) -> bool:
        return self._state == "cancelled"

    def wait(self, timeout: float = 5.0) -> bool:
        """Espera a saber si terminó de hablar. True = terminó."""
        with self._cv:
            self._cv.wait_for(lambda: self._state != "open", timeout)
            return self._state != "cancelled"


class Listener:
    """Escucha continua. Detecta turnos de voz con VAD y los entrega como ``Utterance``."""

    def __init__(self, on_utterance: Callable[[Utterance], None]) -> None:
        self.on_utterance = on_utterance
        self.sample_rate = config.SAMPLE_RATE
        self.frame_len = int(self.sample_rate * config.FRAME_MS / 1000)
        self.vad = webrtcvad.Vad(config.VAD_AGGRESSIVENESS)

        self._paused = threading.Event()
        self._stream = None

        self._voiced: list[np.ndarray] = []
        self._preroll: collections.deque[np.ndarray] = collections.deque(
            maxlen=max(1, config.PREROLL_MS // config.FRAME_MS)
        )
        self._current: Utterance | None = None
        self._reset()

        self._silence_limit = max(1, config.SILENCE_MS // config.FRAME_MS)
        self._early_limit = min(self._silence_limit, max(1, config.EARLY_SILENCE_MS // config.FRAME_MS))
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
        if self._current is not None:
            self._current.finish()  # nadie debe quedarse esperando un final que no llegará
        self._current = None
        self._triggered = False
        self._voiced = []
        self._preroll.clear()
        self._speech_run = 0
        self._silence_run = 0

    def _callback(self, indata, _frames, _time, _status) -> None:
        if self._paused.is_set():
            return
        frame = indata[:, 0].copy()
        if len(frame) == self.frame_len:
            levels.set_mic(frame)
            self.feed(frame)

    def feed(self, frame: np.ndarray) -> None:
        """Procesa un frame int16 de FRAME_MS. Lo usa también ``neo.bench`` sin micrófono."""
        is_speech = self.vad.is_speech(frame.tobytes(), self.sample_rate)

        if not self._triggered:
            self._preroll.append(frame)
            self._speech_run = self._speech_run + 1 if is_speech else 0
            if self._speech_run >= 3:
                self._triggered = True
                self._voiced = list(self._preroll)
                self._silence_run = 0
            return

        self._voiced.append(frame)
        if is_speech:
            self._silence_run = 0
            if self._current is not None:
                current, self._current = self._current, None
                if not current.cancel():
                    # NEO ya actuó con lo anterior: esto es otra frase, no la misma alargada.
                    self._voiced = [frame]
        else:
            self._silence_run += 1

        if self._current is None and self._silence_run == self._early_limit:
            self._deliver()
        if self._silence_run >= self._silence_limit or len(self._voiced) >= self._max_frames:
            if self._current is None and self._silence_run < self._early_limit:
                self._deliver()
            self._reset()

    def _deliver(self) -> None:
        if len(self._voiced) < self._min_frames:
            return
        audio = np.concatenate(self._voiced).astype(np.float32) / 32768.0
        ended_at = time.perf_counter() - self._silence_run * config.FRAME_MS / 1000
        self._current = Utterance(audio, ended_at)
        self.on_utterance(self._current)
