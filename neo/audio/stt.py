from __future__ import annotations

import logging
import os
import sys
from pathlib import Path

import numpy as np

from neo import config

log = logging.getLogger("neo.stt")


def _register_cuda_dlls() -> None:
    if getattr(sys, "frozen", False):
        dirs = [Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))]
    else:
        base = Path(sys.prefix) / "Lib" / "site-packages" / "nvidia"
        dirs = list(base.glob("*/bin")) if base.exists() else []
    for bin_dir in dirs:
        path = str(bin_dir)
        if not os.path.isdir(path):
            continue
        try:
            os.add_dll_directory(path)
        except OSError:
            pass
        current = os.environ.get("PATH", "")
        if path not in current:
            os.environ["PATH"] = path + os.pathsep + current


_register_cuda_dlls()

from faster_whisper import WhisperModel  # noqa: E402


class Transcriber:
    def __init__(self) -> None:
        self.device = ""
        self.model = self._load_model()

    def _load_model(self) -> WhisperModel:
        wanted = config.WHISPER_DEVICE
        attempts: list[tuple[str, str]] = []
        if wanted in ("auto", "cuda"):
            attempts.append(("cuda", "float16"))
        if wanted in ("auto", "cpu"):
            attempts.append(("cpu", "int8"))

        last_error: Exception | None = None
        for device, compute_type in attempts:
            try:
                model = WhisperModel(
                    config.WHISPER_MODEL,
                    device=device,
                    compute_type=compute_type,
                )
                self._warmup(model)
                self.device = device
                log.info("Whisper '%s' cargado en %s (%s).", config.WHISPER_MODEL, device, compute_type)
                return model
            except Exception as exc:  # noqa: BLE001
                last_error = exc
                log.warning("Falló carga de Whisper en %s: %s", device, exc)

        raise RuntimeError(f"No se pudo cargar Whisper en ningún dispositivo: {last_error}")

    @staticmethod
    def _warmup(model: WhisperModel) -> None:
        silence = np.zeros(config.SAMPLE_RATE, dtype=np.float32)
        segments, _ = model.transcribe(silence, language=config.WHISPER_LANGUAGE)
        for _ in segments:
            pass

    def transcribe(self, audio: np.ndarray) -> str:
        audio = np.asarray(audio, dtype=np.float32).flatten()
        if audio.size == 0:
            return ""
        segments, _ = self.model.transcribe(
            audio,
            language=config.WHISPER_LANGUAGE,
            beam_size=1,
            vad_filter=True,
            # Cada turno es independiente: condicionar al texto previo repite alucinaciones.
            condition_on_previous_text=False,
            hotwords=config.WHISPER_HOTWORDS or None,
        )
        return " ".join(seg.text.strip() for seg in segments).strip()
