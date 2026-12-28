"""Mide NEO, etapa por etapa, y deja un informe que se puede repetir.

    python -m neo.bench auto       lo mide solo, con la voz de Piper; también está en el panel, en Rendimiento
    python -m neo.bench record     graba las 60 frases de neo/data/bench.jsonl (unos 10 minutos)
    python -m neo.bench run        las pasa por NEO en tiempo real y escribe bench/results/

Usa los modelos y el altavoz de verdad, pero no abre, cierra ni apaga nada: las acciones se
sustituyen, y con la voz de Piper el altavoz calla. El audio entra al mismo ritmo que por el
micrófono, así que la espera de silencio también cuenta. Las grabaciones se quedan en tu carpeta
de datos y no van al repositorio.
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import platform
import re
import subprocess
import sys
import tempfile
import threading
import time
import wave
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any
from unittest.mock import patch

import numpy as np

from neo import __version__, config, logsetup
from neo.paths import BASE_DIR, DATA_DIR
from neo.store import Store, percentile
from neo.text import normalize

RESULTS = DATA_DIR / "bench" / "results"
PHRASES = Path(__file__).with_name("data") / "bench.jsonl"
STAGES = ("silence", "stt", "decide", "answer", "first_audio")
_SAFE = {"open_app": "Abierto.", "close_app": "Cerrado.", "set_volume": "Volumen al 50 por ciento.",
         "set_volume_percent": "Volumen al 50 por ciento.", "media_control": "Listo.", "type_text": "Escrito.",
         "open_url": "Abriendo.", "show_desktop": "Mostrando el escritorio.", "search_files": "Encontré el archivo.",
         "take_screenshot": "Captura guardada.", "lock_pc": "Bloqueando.", "sleep_pc": "Suspendiendo.",
         "shutdown_pc": "Apagando.", "restart_pc": "Reiniciando."}


def phrases() -> list[dict[str, str]]:
    return [json.loads(line) for line in PHRASES.read_text("utf-8").splitlines() if line.strip()]


def read_wav(path: Path) -> np.ndarray:
    with wave.open(str(path)) as f:
        if (f.getframerate(), f.getnchannels(), f.getsampwidth()) != (config.SAMPLE_RATE, 1, 2):
            raise ValueError(f"{path.name}: tiene que ser WAV mono de 16 bits a {config.SAMPLE_RATE} Hz")
        return np.frombuffer(f.readframes(f.getnframes()), np.int16)


def word_errors(wanted: str, heard: str) -> tuple[int, int]:
    """(palabras mal, palabras totales): distancia de edición por palabras, sin tildes ni signos."""
    a, b = (re.findall(r"\w+", normalize(t)) for t in (wanted, heard))
    row = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        previous, row[0] = row[0], i
        for j, y in enumerate(b, 1):
            previous, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, previous + (x != y))
    return row[-1], len(a)


def label(turn: dict[str, Any]) -> str:
    """Qué hizo NEO, con los nombres de bench.jsonl."""
    from neo.brain import intents, router

    if turn["route"] in ("agenda", "documents"):
        return turn["route"]
    if turn["route"] == "router":
        return turn["router"]
    if turn["route"] == "rules":
        return router.label(intents.parse(turn["text"]))
    if turn["route"] == "agent" and turn["action"]:  # el LLM pidió una herramienta
        return {"get_weather": "weather", "set_volume_percent": "volume_set"}.get(turn["action"], turn["action"])
    return "other"


# ---------- grabar ----------
def record(folder: Path) -> int:
    import sounddevice as sd

    folder.mkdir(parents=True, exist_ok=True)
    rows = phrases()
    print("Lee cada frase como le hablas a NEO. Donde veas '...' haz una pausa de medio segundo.\n"
          "Enter empieza, Enter termina. Escribe s para saltarla. Ctrl+C sale; lo grabado se conserva.\n")
    for i, row in enumerate(rows, 1):
        path = folder / f"{i:02d}.wav"
        if path.exists():
            continue
        if input(f"[{i}/{len(rows)}] Neo, {row['text']}   ").strip().lower() == "s":
            continue
        blocks: list[np.ndarray] = []
        with sd.InputStream(samplerate=config.SAMPLE_RATE, channels=1, dtype="int16",
                            callback=lambda data, *_a, blocks=blocks: blocks.append(data[:, 0].copy())):
            input("   grabando... Enter al terminar ")
        save_wav(path, np.concatenate(blocks))
    print(f"Listo: {len(list(folder.glob('*.wav')))} grabaciones en {folder}")
    return 0


def save_wav(path: Path, pcm: np.ndarray) -> None:
    with wave.open(str(path), "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(config.SAMPLE_RATE)
        out.writeframes(pcm.astype(np.int16).tobytes())


def synthesize(folder: Path) -> None:
    """Las mismas frases con la voz de NEO. Una voz limpia y sin cuarto: el tiempo vale, el oído no se sabe."""
    from neo.audio.tts import PiperProcess

    folder.mkdir(parents=True, exist_ok=True)
    piper = PiperProcess(Path(config.PIPER_EXE), Path(config.PIPER_VOICE))
    try:
        for i, row in enumerate(phrases(), 1):
            if (path := folder / f"{i:02d}.wav").exists():
                continue
            pcm, rate = piper.synth(f"Neo, {row['text']}".replace("...", ", "))
            at = np.arange(0, len(pcm), rate / config.SAMPLE_RATE)
            voice = np.interp(at, np.arange(len(pcm)), pcm)
            save_wav(path, np.concatenate([np.zeros(config.SAMPLE_RATE // 4), voice]))
    finally:
        piper.close()


# ---------- medir ----------
def play(assistant: Any, pcm: np.ndarray, realtime: bool = True) -> None:
    """Mete el audio como si viniera del micrófono, con el silencio que sigue a una frase."""
    listener = assistant.listener
    size, tail = listener.frame_len, np.zeros(int(config.SAMPLE_RATE * (config.SILENCE_MS / 1000 + 0.4)), np.int16)
    pcm = np.concatenate([pcm, tail])
    start = time.perf_counter()
    for n, i in enumerate(range(0, len(pcm) - size + 1, size), 1):
        if realtime and (ahead := start + n * config.FRAME_MS / 1000 - time.perf_counter()) > 0:
            time.sleep(ahead)
        listener.feed(pcm[i:i + size])


def measure(assistant: Any, folder: Path, rows: list[dict[str, str]], realtime: bool = True,
            told: Callable[[int], None] = lambda _n: None) -> list[dict]:
    worker = threading.Thread(target=assistant.work, daemon=True)
    worker.start()
    out = []
    for i, row in enumerate(rows, 1):
        path = folder / f"{i:02d}.wav"
        if not path.exists():
            continue
        last = max((t["id"] for t in assistant.store.turns(1)), default=0)
        play(assistant, read_wav(path), realtime)
        idle = threading.Event()
        assistant.utterances.put(idle)  # sale cuando todo lo anterior terminó
        idle.wait(120)
        turns = [t for t in assistant.store.turns(10) if t["id"] > last][::-1]
        assistant.pending, assistant.active_until = None, 0.0
        assistant.brain.turns.clear()
        errors, words = word_errors(row["text"], " ".join(t["text"] for t in turns))
        out.append({"n": i, "wanted": row["text"], "intent": row["intent"], "heard": [t["text"] for t in turns],
                    "did": label(turns[0]) if turns else None, "route": turns[0]["route"] if turns else None,
                    "early": bool(turns and turns[0]["early"]), "cut": len(turns) > 1, "word_errors": errors,
                    "words": words, "outcome": turns[0]["outcome"] if turns else "missed",
                    "spans": turns[0]["spans"] if turns else {}})
        first = out[-1]["spans"].get("first_audio")
        told(i)
        print(f"{i:02d} {'ok ' if out[-1]['did'] == row['intent'] else 'MAL'} {first or '—':>6} ms  {row['text']}")
    assistant.utterances.put(None)
    worker.join(10)
    return out


def summary(results: list[dict]) -> dict[str, Any]:
    def group(kind: str) -> list[dict]:
        orders = ("rules", "router")
        return [r for r in results if r["spans"] and (kind == "all" or (r["route"] in orders) == (kind == "orders"))]

    latency = {}
    for kind in ("all", "orders", "rest"):
        latency[kind] = {}
        for stage in STAGES:
            values = [r["spans"][stage] for r in group(kind) if stage in r["spans"]]
            if values:
                latency[kind][stage] = {"n": len(values), "p50": percentile(values, 50), "p90": percentile(values, 90)}
    return {"phrases": len(results), "right": sum(r["did"] == r["intent"] for r in results),
            "missed": sum(r["outcome"] == "missed" for r in results), "cut": sum(r["cut"] for r in results),
            "early": sum(r["early"] for r in results), "word_errors": sum(r["word_errors"] for r in results),
            "words": sum(r["words"] for r in results), "latency": latency}


def machine() -> dict[str, str]:
    def run(*command: str) -> str:
        try:
            return subprocess.run(command, capture_output=True, text=True, timeout=10, cwd=BASE_DIR).stdout.strip()
        except (OSError, subprocess.TimeoutExpired):
            return ""

    return {"date": datetime.now().isoformat(timespec="seconds"), "neo": __version__,
            "commit": run("git", "rev-parse", "--short", "HEAD") or "?",
            "changes": "yes" if run("git", "status", "--porcelain", "-uno") else "no",
            "system": platform.platform(), "cpu": platform.processor() or platform.machine(),
            "gpu": run("nvidia-smi", "--query-gpu=name,memory.used,memory.total,driver_version",
                       "--format=csv,noheader")
            or "none", "llm": config.OLLAMA_MODEL, "whisper": config.WHISPER_MODEL,
            "early_ms": str(config.EARLY_SILENCE_MS), "silence_ms": str(config.SILENCE_MS),
            "router": config.ROUTER_MODE}


def markdown(report: dict[str, Any]) -> str:
    m, s = report["machine"], report["summary"]
    out = [f"# NEO {m['neo']} · {m['date'][:10]}", "", *(f"- {k}: {v}" for k, v in m.items()), "",
           "| | |", "|---|---:|", f"| Phrases | {s['phrases']} |", f"| Right action | {s['right']} |",
           f"| Not heard | {s['missed']} |", f"| Cut in two | {s['cut']} |",
           f"| Acted before the full silence | {s['early']} |",
           f"| Word error rate | {s['word_errors']}/{s['words']} |", "",
           "Milliseconds from the end of the voice, p50 / p90 (n):", "",
           "| Stage | All | Orders | Everything else |", "|---|---:|---:|---:|"]
    for stage in STAGES:
        cells = [f"{v['p50']} / {v['p90']} ({v['n']})" if (v := s["latency"][k].get(stage)) else "—"
                 for k in ("all", "orders", "rest")]
        out.append(f"| {stage} | {' | '.join(cells)} |")
    wrong = [r for r in report["results"] if r["did"] != r["intent"]]
    if wrong:
        out += ["", "Wrong:", ""] + [f"- “{r['wanted']}” → heard {r['heard']}, did {r['did']}" for r in wrong]
    return "\n".join(out) + "\n"


def run(folder: Path, out: Path, voice: str = "own", told: Callable[[int], None] = lambda _n: None) -> int:
    if not any(folder.glob("*.wav")):
        print(f"No hay grabaciones en {folder}. Empieza con: python -m neo.bench record", file=sys.stderr)
        return 2
    if config.SILENCE_MS > 600:
        print(f"Aviso: tu .env tiene SILENCE_MS={config.SILENCE_MS}; el valor nuevo es 600. Cuenta en el resultado.\n")
    from neo.assistant import Assistant
    from neo.system import pc_control, vision, web

    # Nada de esta medición debe mezclarse con tu uso real ni guardarse en tu memoria.
    config.AUDIO_DIR, config.KEEP_AUDIO_DAYS = tempfile.mkdtemp(), 0
    config.CONVERSATION_ENABLED = config.LEARNING_ENABLED = config.BARGEIN_ENABLED = False
    config.SECURITY_AUDIT, config.FOLLOWUP_SECONDS, config.CLOUD_ENABLED = False, 0, False
    config.MEMORY_DB = str(Path(tempfile.mkdtemp()) / "memory.db")
    config.REMINDERS_DB = str(Path(tempfile.mkdtemp()) / "reminders.db")
    patches = [patch.object(pc_control, name, lambda *_a, reply=reply, **_k: reply) for name, reply in _SAFE.items()]
    patches += [patch.object(web, "web_search", lambda *_a: "Encontré un resultado."),
                patch.object(web, "weather", lambda *_a: "Hay 28 grados."),
                patch.object(vision, "look", lambda *_a: "Veo un editor de código.")]
    for p in patches:
        p.start()
    if voice == "piper":
        from neo.audio import tts
        patches.append(patch.object(tts, "VOLUME", 0))
    assistant = Assistant(lambda *_a: None, Store(Path(tempfile.mkdtemp()) / "bench.db"))
    try:
        assistant.load()
        if assistant.brain.trouble:
            print(assistant.brain.trouble, file=sys.stderr)
            return 1
        results = measure(assistant, folder, phrases(), told=told)
    finally:
        assistant.stop()
        for p in patches:
            p.stop()
    report = {"machine": machine() | {"voice": voice}, "summary": summary(results), "results": results}
    out.mkdir(parents=True, exist_ok=True)
    name = f"{report['machine']['date'][:16].replace(':', '')}-{report['machine']['commit']}"
    (out / f"{name}.json").write_text(json.dumps(report, ensure_ascii=False, indent=1) + "\n", "utf-8")
    (out / f"{name}.md").write_text(markdown(report), "utf-8")
    print("\n" + markdown(report) + f"\nGuardado en {out / name}.md")
    return 0


def auto(out: Path) -> int:
    """Todo sin grabar nada. El panel lee el avance en ``progress.json``."""
    out.mkdir(parents=True, exist_ok=True)
    folder, progress, total = DATA_DIR / "bench-piper", out / "progress.json", len(phrases())

    def told(n: int, **more: Any) -> None:
        progress.write_text(json.dumps({"done": n, "of": total, "pid": os.getpid(), **more}), "utf-8")

    told(0)
    try:
        synthesize(folder)
        code = run(folder, out, "piper", told)
        told(total, code=code, **({} if code == 0 else {"error": "NEO no pudo arrancar; mira bench.log"}))
    except Exception as e:  # noqa: BLE001
        logging.getLogger("neo.bench").exception("La medición falló")
        told(0, code=1, error=str(e))
        return 1
    return code


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="neo.bench", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=("auto", "record", "run"))
    parser.add_argument("--folder", type=Path, default=DATA_DIR / "bench")
    parser.add_argument("--out", type=Path, default=RESULTS)
    ns = parser.parse_args(argv)
    if ns.command == "auto":
        logsetup.configure(name="bench.log")
    if sys.stdout is None:  # un .exe de ventana no tiene consola
        sys.stdout = sys.stderr = open(os.devnull, "w", encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if ns.command == "auto":
        return auto(ns.out)
    return record(ns.folder) if ns.command == "record" else run(ns.folder, ns.out)


if __name__ == "__main__":
    raise SystemExit(main())
