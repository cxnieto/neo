"""Voz de salida de NEO.

Dos hilos en cadena para que la voz empiece cuanto antes:

    feed(frase) → [síntesis] → cola de PCM → [reproducción] → altavoz

Mientras suena la frase 1 ya se sintetiza la 2. Piper corre como **un solo proceso
vivo** (``--output_dir``: por cada línea escribe un WAV e imprime su ruta), así el
modelo .onnx se carga una vez y no en cada respuesta. Respaldo: edge-tts (nube), solo si se permite.
"""
from __future__ import annotations

import io
import json
import locale
import logging
import os
import queue
import re
import shutil
import subprocess
import tempfile
import threading
import time
import wave
from collections import OrderedDict
from pathlib import Path

import numpy as np

from neo import config
from neo.audio import levels
from neo.text import split_sentences

log = logging.getLogger("neo.tts")

_CREATE_NO_WINDOW = 0x08000000
_BLOCK = 1024          # frames por escritura: stop() corta en ≤ ~50 ms
_SYNTH_TIMEOUT = 30.0  # s máximos para que Piper devuelva una frase
_MAX_PIPER_FAILURES = 3
_CACHED = 128          # frases ya sintetizadas que se guardan
_CACHED_CHARS = 60     # solo las cortas: las que NEO repite ("Listo.", "¿Dime, Mr. C?")
VOLUME = 1             # 0 = habla en silencio (``neo.bench auto``): mide lo mismo sin molestar
COMMON = ("Listo.", "¿Dime, Mr. C?", "Cancelado, Mr. C. Aquí me detengo.", "Entendido, Mr. C. Lo dejo así.",
          "Silencio activado.", "Silencio quitado.", "Mostrando el escritorio.")
_MARKUP = re.compile(r"[*_#`>|~]+")


def clean_for_speech(text: str) -> str:
    """Quita marcas de markdown que el TTS leería en voz alta."""
    return " ".join(_MARKUP.sub(" ", text or "").split())


def to_int16(audio: np.ndarray) -> np.ndarray:
    if audio.dtype == np.int16:
        return audio
    return (np.clip(audio, -1.0, 1.0) * 32767).astype(np.int16)


def read_wav(path: Path) -> tuple[np.ndarray, int]:
    with wave.open(str(path), "rb") as wav:
        rate = wav.getframerate()
        pcm = np.frombuffer(wav.readframes(wav.getnframes()), dtype=np.int16)
        if wav.getnchannels() > 1:
            pcm = pcm.reshape(-1, wav.getnchannels())[:, 0].copy()
    return pcm, rate


class PiperProcess:
    """piper.exe persistente: una línea por stdin → un WAV en ``out_dir``."""

    def __init__(self, exe: Path, voice: Path) -> None:
        self.exe, self.voice = exe, voice
        self.out_dir = Path(tempfile.mkdtemp(prefix="neo_tts_"))
        self._proc: subprocess.Popen | None = None
        self._lines: queue.Queue[bytes | None] = queue.Queue()
        self._lock = threading.Lock()

    def start(self) -> None:
        self._proc = subprocess.Popen(
            [str(self.exe), "--model", str(self.voice), "--output_dir", str(self.out_dir)],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            creationflags=_CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
        # Cola propia por proceso: un lector viejo no contamina al nuevo.
        self._lines = lines = queue.Queue()
        threading.Thread(target=self._read, args=(self._proc, lines),
                         name="piper-stdout", daemon=True).start()

    @staticmethod
    def _read(proc: subprocess.Popen, lines: queue.Queue) -> None:
        for raw in proc.stdout:
            lines.put(raw)
        lines.put(None)

    def alive(self) -> bool:
        return self._proc is not None and self._proc.poll() is None

    def synth(self, text: str) -> tuple[np.ndarray, int]:
        line = " ".join(text.split())
        with self._lock:
            for attempt in (1, 2):
                if not self.alive():
                    self.start()
                try:
                    self._proc.stdin.write((line + "\n").encode("utf-8"))
                    self._proc.stdin.flush()
                    raw = self._lines.get(timeout=_SYNTH_TIMEOUT)
                    if raw is None:
                        raise BrokenPipeError("piper terminó")
                    path = self._resolve(raw)
                    try:
                        return read_wav(path)
                    finally:
                        path.unlink(missing_ok=True)
                except (OSError, queue.Empty, wave.Error) as exc:
                    log.warning("Piper falló (intento %d): %s", attempt, exc)
                    self.kill()
        raise RuntimeError("Piper no respondió")

    def _resolve(self, raw: bytes) -> Path:
        # Piper imprime la ruta en la codificación ANSI de Windows.
        path = Path(raw.decode(locale.getpreferredencoding(False), "replace").strip())
        if path.is_file():
            return path
        wavs = sorted(self.out_dir.glob("*.wav"), key=lambda p: p.stat().st_mtime)
        if not wavs:
            raise FileNotFoundError(f"Piper no dejó el WAV: {path}")
        return wavs[-1]

    def kill(self) -> None:
        if self._proc is not None:
            try:
                self._proc.kill()
            except OSError:
                pass
            self._proc = None

    def close(self) -> None:
        self.kill()
        shutil.rmtree(self.out_dir, ignore_errors=True)


class Speaker:
    """Voz de salida con cola: ``feed`` encola frases y vuelve al instante.

    ``is_playing()`` es True desde el primer ``feed`` hasta que la última frase
    termina de sonar. ``stop()`` (barge-in) vacía la cola y corta el audio.
    """

    def __init__(self) -> None:
        self.enabled = config.TTS_ENABLED
        self.engine = config.TTS_ENGINE
        # perf_counter del primer audio desde el último reset (lo pone a None quien mide).
        self.first_audio_at: float | None = None

        self._gen = 0       # sube con cada stop(): lo encolado antes se descarta
        self._pending = 0   # frases encoladas que aún no terminan de sonar
        self._cv = threading.Condition()
        self._synth_q: queue.Queue[tuple[int, str]] = queue.Queue()
        self._play_q: queue.Queue[tuple[int, np.ndarray, int]] = queue.Queue()
        self._closed = False
        self._cache: OrderedDict[str, tuple[np.ndarray, int]] = OrderedDict()

        self._piper: PiperProcess | None = None
        self._piper_failures = 0
        self._voice: tuple[Path, Path] | None = None  # (piper.exe, voz.onnx)
        if self.engine == "piper":
            exe, voice = Path(config.PIPER_EXE), Path(config.PIPER_VOICE)
            if exe.exists() and voice.exists():
                self._voice = (exe, voice)
                self._piper = PiperProcess(exe, voice)
                try:
                    self._piper.start()  # carga el modelo ya, no en la 1.ª frase
                except OSError:
                    log.exception("No pude lanzar Piper")
                    self._piper, self.engine = None, "edge"
            else:
                log.warning("Piper no encontrado; la voz de la nube solo se usa con CLOUD_ENABLED=1.")
                self.engine = "edge"

        if self._piper is not None:
            for text in COMMON:
                self._synth_q.put((-1, text))
        threading.Thread(target=self._synth_loop, name="tts-synth", daemon=True).start()
        threading.Thread(target=self._play_loop, name="tts-play", daemon=True).start()

    # ---------- API ----------
    def feed(self, text: str) -> None:
        """Encola una frase para decirla en cuanto se pueda."""
        text = clean_for_speech(text)
        if not self.enabled or not text:
            return
        with self._cv:
            self._pending += 1
            gen = self._gen
        self._synth_q.put((gen, text))

    def play_async(self, text: str) -> None:
        """Dice un texto completo sin bloquear (partido en frases)."""
        for sentence in split_sentences(text, config.STREAM_MIN_CHARS):
            self.feed(sentence)

    def say(self, text: str) -> None:
        """Dice un texto y espera a que termine."""
        self.play_async(text)
        self.wait()

    def wait(self, timeout: float | None = None) -> bool:
        with self._cv:
            return self._cv.wait_for(lambda: self._pending == 0, timeout)

    def is_playing(self) -> bool:
        with self._cv:
            return self._pending > 0

    def stop(self) -> None:
        with self._cv:
            self._gen += 1
            self._pending = 0
            self._cv.notify_all()
        for q in (self._synth_q, self._play_q):
            while True:
                try:
                    q.get_nowait()
                except queue.Empty:
                    break

    def close(self) -> None:
        self.stop()
        self._closed = True
        if self._piper is not None:
            self._piper.close()

    # ---------- hilos ----------
    def _current(self, gen: int) -> bool:
        with self._cv:
            return gen == self._gen

    def _done(self, gen: int) -> None:
        with self._cv:
            if gen == self._gen and self._pending > 0:
                self._pending -= 1
                self._cv.notify_all()

    def _synth_loop(self) -> None:
        while not self._closed:
            gen, text = self._synth_q.get()
            if gen == -1:  # frase común: se deja lista, no suena
                try:
                    self._cached(text)
                except Exception:  # noqa: BLE001
                    log.warning("No pude preparar «%s»", text, exc_info=True)
                continue
            if not self._current(gen):
                continue
            try:
                pcm, rate = self._cached(text)
            except Exception:  # noqa: BLE001
                log.exception("Error al sintetizar voz")
                self._done(gen)
                continue
            if pcm.size and self._current(gen):
                self._play_q.put((gen, pcm, rate))
            else:
                self._done(gen)

    def _play_loop(self) -> None:
        import sounddevice as sd

        stream: sd.OutputStream | None = None
        while not self._closed:
            gen, pcm, rate = self._play_q.get()
            if not self._current(gen):
                continue
            try:
                if stream is None or stream.samplerate != rate:
                    if stream is not None:
                        stream.close()
                    stream = sd.OutputStream(samplerate=rate, channels=1, dtype="int16")
                if not stream.active:
                    stream.start()
                for i in range(0, len(pcm), _BLOCK):
                    if not self._current(gen):
                        stream.abort()  # barge-in: descarta lo que queda en el buffer
                        break
                    if i == 0:
                        with self._cv:
                            if self.first_audio_at is None and gen == self._gen:
                                self.first_audio_at = time.perf_counter()
                    block = pcm[i:i + _BLOCK]
                    levels.set_out(block)
                    stream.write(block if VOLUME else np.zeros_like(block))
                else:
                    if self._play_q.empty():
                        stream.stop()  # espera a que el buffer termine de sonar
            except Exception:  # noqa: BLE001
                log.exception("Error reproduciendo voz")
                if stream is not None:
                    stream.close()
                stream = None
            finally:
                self._done(gen)

    # ---------- síntesis ----------
    def _cached(self, text: str) -> tuple[np.ndarray, int]:
        """Solo la usa el hilo de síntesis, así que no necesita candado."""
        if text in self._cache:
            self._cache.move_to_end(text)
            return self._cache[text]
        found = self._render(text)
        if len(text) <= _CACHED_CHARS and found[0].size:
            self._cache[text] = found
            if len(self._cache) > _CACHED:
                self._cache.popitem(last=False)
        return found

    def _render(self, text: str) -> tuple[np.ndarray, int]:
        if self._piper is not None:
            try:
                pcm = self._piper.synth(text)
                self._piper_failures = 0
                return pcm
            except Exception:  # noqa: BLE001
                log.exception("Piper persistente falló")
                self._piper_failures += 1
                if self._piper_failures >= _MAX_PIPER_FAILURES:
                    log.warning("Desactivo Piper persistente; sigo con Piper por frase.")
                    self._piper.close()
                    self._piper = None
        if self._voice is not None:
            try:
                return self._piper_oneshot(text)
            except Exception:  # noqa: BLE001
                log.exception("Piper falló con esta frase")
        if config.TTS_ENGINE != "edge" and not config.CLOUD_ENABLED:
            # Lo que NEO dice puede ser tuyo: sin tu permiso no va a ningún servidor. La respuesta ya está en pantalla.
            log.error("Sin voz local y con la nube apagada: esta frase no suena.")
            return np.zeros(0, np.int16), 22050
        pcm, rate = self._edge_pcm(text)
        return to_int16(pcm), rate

    def _piper_oneshot(self, text: str) -> tuple[np.ndarray, int]:
        """Un proceso por frase (modo anterior). Respaldo local si el persistente falla."""
        exe, voice = self._voice
        proc = subprocess.run(
            [str(exe), "--model", str(voice), "--output-raw"],
            input=text.encode("utf-8"), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            timeout=_SYNTH_TIMEOUT,
            creationflags=_CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
        return np.frombuffer(proc.stdout, dtype=np.int16), voice_sample_rate(voice)

    @staticmethod
    def _edge_pcm(text: str) -> tuple[np.ndarray, int]:
        import asyncio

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



def voice_sample_rate(voice: Path) -> int:
    """Frecuencia de la voz Piper según su .onnx.json (22050 si no se puede leer)."""
    try:
        meta = json.loads(Path(f"{voice}.json").read_text(encoding="utf-8"))
        return int(meta["audio"]["sample_rate"])
    except Exception:  # noqa: BLE001
        return 22050
