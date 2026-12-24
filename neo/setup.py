"""Prepara NEO en una PC: descarga lo que pesa demasiado para ir en el instalador.

    NEO.exe --setup                 ventana con el avance (la abre el instalador)
    python -m neo --setup --console   lo mismo, en la terminal

Cada archivo se comprueba con su SHA-256 antes de usarse. Lo ya listo se salta, así que
puedes repetirlo: si algo falló, solo se hace lo que falta.
"""
from __future__ import annotations

import hashlib
import io
import logging
import os
import shutil
import subprocess
import sys
import threading
import urllib.request
import zipfile
from collections.abc import Callable
from pathlib import Path

from neo import config
from neo.paths import DATA_DIR

log = logging.getLogger("neo.setup")
Progress = Callable[[str, float], None]  # (qué hace, avance de 0 a 1; -1 = sin medida)

PIPER = ("https://github.com/rhasspy/piper/releases/download/2023.11.14-2/piper_windows_amd64.zip",
         "f3c58906402b24f3a96d92145f58acba6d86c9b5db896d207f78dc80811efcea")
_VOICE = "https://huggingface.co/rhasspy/piper-voices/resolve/v1.0.0/es/es_MX/ald/medium/es_MX-ald-medium.onnx"
VOICE = {".onnx": (_VOICE, "019b3803293c93e34a206dd2e53a3889209a514e786fd7144f7b70196c579b63"),
         ".onnx.json": (_VOICE + ".json", "efab736e62e5321dd5d063d1b46e63c59ce655419816355b81d025c1a8d6b03c")}
_PYPI = "https://files.pythonhosted.org/packages/"
CUDA = {
    "cublas64_12.dll": (_PYPI + "20/e2/fc9a0e985249d873150276d5afb02e39a66817fedbf1a385724393e505ed/"
                        "nvidia_cublas_cu12-12.9.2.10-py3-none-win_amd64.whl",
                        "623f43027d40d44ceadf0043f002bd25cf353e8f13ce90b9a87057019f560661"),
    "cudnn64_9.dll": (_PYPI + "b7/ec/d95cc4204dd45f40f2d1512f8ff0d4c3fb1810a893fecc79fcea05dfec0e/"
                      "nvidia_cudnn_cu12-9.23.0.39-py3-none-win_amd64.whl",
                      "357e5d59a1b79d27eef754aa79b3d9e7adf11baf86dc928dc114df0033c2c912"),
    "nvrtc64_120_0.dll": (_PYPI + "52/de/823919be3b9d0ccbf1f784035423c5f18f4267fb0123558d58b813c6ec86/"
                          "nvidia_cuda_nvrtc_cu12-12.9.86-py3-none-win_amd64.whl",
                          "72972ebdcf504d69462d3bcd67e7b81edd25d0fb85a2c46d3ea3517666636349"),
}
CUDA_DIR = DATA_DIR / "cuda"
OLLAMA_PAGE = "https://ollama.com/download"


def download(url: str, sha: str, target: Path, progress: Progress, name: str) -> Path:
    """Baja a un .part y solo lo renombra si la suma coincide."""
    target.parent.mkdir(parents=True, exist_ok=True)
    part = target.with_name(target.name + ".part")
    digest = hashlib.sha256()
    try:
        with urllib.request.urlopen(url, timeout=60) as reply, part.open("wb") as out:
            total, done = int(reply.headers.get("Content-Length") or 0), 0
            while block := reply.read(1 << 20):
                out.write(block)
                digest.update(block)
                done += len(block)
                progress(f"{name}: {done >> 20} de {total >> 20} MB", done / total if total else -1)
        if digest.hexdigest() != sha:
            raise RuntimeError(f"{name}: {target.name} llegó distinto al esperado; no lo uso")
        part.replace(target)
    finally:
        part.unlink(missing_ok=True)
    return target


# ---------- pasos: cada uno devuelve lo que quedó hecho, o lanza el porqué ----------
def piper(progress: Progress) -> str:
    if not Path(config.PIPER_EXE).exists():
        folder = DATA_DIR / "piper"
        archive = download(*PIPER, DATA_DIR / "piper.zip", progress, "Voz (programa)")
        with zipfile.ZipFile(archive) as z:
            z.extractall(folder.parent)  # el zip ya trae la carpeta piper/
        archive.unlink()
    for suffix, (url, sha) in VOICE.items():
        path = Path(config.PIPER_VOICE.removesuffix(".onnx") + suffix)
        if not path.exists():
            if not path.name.startswith("es_MX-ald-medium."):
                raise RuntimeError(f"Tu .env pide otra voz y no está: {path}")
            download(url, sha, path, progress, "Voz (es-MX)" if suffix == ".onnx" else "Voz (ajustes)")
    return "Voz lista"


def has_nvidia() -> bool:
    try:
        return subprocess.run(["nvidia-smi", "-L"], capture_output=True, timeout=10,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def cuda(progress: Progress) -> str:
    if config.WHISPER_DEVICE == "cpu" or not has_nvidia():
        return "Sin GPU NVIDIA: el oído usará el procesador"
    installed = Path(sys.prefix) / "Lib" / "site-packages" / "nvidia"
    if any(installed.glob("*/bin/cudnn64_9.dll")):
        return "Librerías de la GPU ya instaladas"
    for dll, (url, sha) in CUDA.items():
        if (CUDA_DIR / dll).exists():
            continue
        wheel = download(url, sha, CUDA_DIR / "wheel.zip", progress, f"GPU ({dll.split('64')[0]})")
        progress("GPU: descomprimiendo", -1)
        with zipfile.ZipFile(wheel) as z:
            # La que sirve de marca va al final: si se corta, el próximo intento lo repite entero.
            for entry in sorted((e for e in z.namelist() if e.lower().endswith(".dll")), key=lambda e: e.endswith(dll)):
                with z.open(entry) as src, (CUDA_DIR / Path(entry).name).open("wb") as out:
                    shutil.copyfileobj(src, out, 1 << 20)
        wheel.unlink()
    return "GPU lista"


def hearing(progress: Progress) -> str:
    from faster_whisper import download_model

    for model in dict.fromkeys((config.WHISPER_MODEL, config.CLASS_WHISPER_MODEL)):
        if not Path(model).is_dir():
            progress(f"Oído (Whisper {model}): puede tardar unos minutos", -1)
            download_model(model)
    return f"Oído listo (Whisper {config.WHISPER_MODEL})"


def meaning(progress: Progress) -> str:
    from cited_rag.embed import E5

    from neo.brain import router

    progress("Modelo para entender órdenes y buscar en tus PDF", -1)
    E5(Path(config.EMBED_DIR))
    if Path(config.ROUTER_MODEL).exists():
        return "Router ya entrenado"
    progress("Entrenando el router", -1)
    return "Router: " + router.train()


def llm(progress: Progress) -> str:
    from neo.brain.llm import connect_ollama

    progress("Buscando Ollama", -1)
    if (client := connect_ollama()) is None:
        raise RuntimeError(f"falta Ollama. Instálalo desde {OLLAMA_PAGE} y repite la preparación")
    if config.OLLAMA_MODEL not in {m.model for m in client.list().models}:
        for part in client.pull(config.OLLAMA_MODEL, stream=True):
            total, done = part.total or 0, part.completed or 0
            progress(f"Cerebro ({config.OLLAMA_MODEL}): {done >> 20} de {total >> 20} MB" if total
                     else f"Cerebro: {part.status}", done / total if total else -1)
    return f"Cerebro listo ({config.OLLAMA_MODEL})"


STEPS: tuple[tuple[str, Callable[[Progress], str]], ...] = (
    ("Voz", piper), ("GPU", cuda), ("Oído", hearing), ("Router y documentos", meaning), ("Cerebro", llm))


def run(progress: Progress, line: Callable[[str], None]) -> int:
    """Hace todos los pasos. Uno que falle no impide los demás. Devuelve cuántos fallaron."""
    failed = 0
    for name, step in STEPS:
        try:
            line(f"[OK]  {step(progress)}")
        except Exception as exc:  # noqa: BLE001
            log.exception("Falló la preparación: %s", name)
            line(f"[FALTA] {name}: {exc}")
            failed += 1
    line("NEO está listo." if not failed else "Quedó algo pendiente. Puedes repetir la preparación cuando quieras.")
    return failed


def _console() -> int:
    last = [""]

    def progress(text: str, share: float) -> None:
        mark = f"{text.split(':')[0]} {int(share * 10)}"
        if mark != last[0]:  # una línea por cada 10 %, no una por bloque
            last[0] = mark
            print("     ", text)

    return run(progress, print)


def _window() -> int:
    import tkinter as tk
    from tkinter import ttk

    root = tk.Tk()
    root.title("Preparar NEO")
    root.geometry("620x320")
    root.configure(bg="#0a0f1e")
    text = tk.Text(root, bg="#0a0f1e", fg="#e6f1ff", bd=0, padx=16, pady=16, font=("Segoe UI", 10), wrap="word")
    text.pack(fill="both", expand=True)
    status = tk.Label(root, bg="#0a0f1e", fg="#8892b0", anchor="w", padx=16, font=("Segoe UI", 10))
    status.pack(fill="x")
    bar = ttk.Progressbar(root, maximum=1)
    bar.pack(fill="x", padx=16, pady=(4, 16))
    state = {"status": "Empezando", "share": -1.0, "failed": None}
    lines: list[str] = []

    def work() -> None:
        state["failed"] = run(lambda what, share: state.update(status=what, share=share), lines.append)

    def refresh() -> None:  # Tk solo se toca desde su hilo
        while lines:
            text.insert("end", lines.pop(0) + "\n")
            text.see("end")
        done = state["failed"] is not None
        status["text"] = "Puedes cerrar esta ventana." if done else state["status"]
        bar["value"] = 1 if done else max(0.0, state["share"])
        root.after(150, refresh)

    threading.Thread(target=work, daemon=True).start()
    refresh()
    root.mainloop()
    return 1 if state["failed"] is None else state["failed"]


def main() -> int:
    from neo import logsetup

    logsetup.configure(name="setup.log")
    if sys.stdout is None:  # .exe sin consola: algunas librerías escriben su avance ahí
        sys.stdout = sys.stderr = io.StringIO()
    os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
    return min(1, _console() if "--console" in sys.argv else _window())


if __name__ == "__main__":
    raise SystemExit(main())
