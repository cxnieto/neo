"""¿El .exe quedó completo? ``NEO.exe --smoke`` lo revisa sin micrófono, modelos ni internet.

Lo usa el CI con el instalador recién hecho. Escribe ``smoke.txt`` en la carpeta de datos,
porque un .exe de ventana no tiene consola.
"""
from __future__ import annotations

import traceback
from collections.abc import Callable
from importlib import import_module

import numpy as np

from neo.paths import DATA_DIR

MODULES = ("neo.app", "neo.setup", "neo.jobs", "neo.panel.app", "neo.audio.stt", "neo.audio.tts", "neo.brain.cloud",
           "neo.study.library", "neo.system.pc_control", "neo.system.vision", "neo.system.web", "sounddevice",
           "onnxruntime", "tokenizers", "av", "edge_tts", "ollama", "pypdf")


def _voiceprint() -> None:
    from neo.audio import voiceprint

    t = np.arange(32000) / 16000
    voice = 0.1 * sum(np.sin(2 * np.pi * 120 * k * t) / k for k in range(1, 20))
    assert voiceprint.embed(voice.astype(np.float32)).shape == (256,)


def _files() -> None:
    from neo import guard
    from neo.brain import persona, router

    assert router.phrases()
    assert persona._PATH.exists()
    guard.Guard()


def _hearing() -> None:
    from faster_whisper.vad import get_speech_timestamps

    get_speech_timestamps(np.zeros(16000, np.float32))


def main() -> int:
    checks: list[tuple[str, Callable[[], object]]] = [(m, lambda m=m: import_module(m)) for m in MODULES]
    checks += [("files", _files), ("voiceprint", _voiceprint), ("vad", _hearing)]
    lines, failed = [], 0
    for name, check in checks:
        try:
            check()
            lines.append(f"ok    {name}")
        except Exception:  # noqa: BLE001
            failed += 1
            lines.append(f"FAIL  {name}\n{traceback.format_exc()}")
    (DATA_DIR / "smoke.txt").write_text("\n".join(lines) + "\n", "utf-8")
    return min(1, failed)
