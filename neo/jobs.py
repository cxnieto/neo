"""Trabajos largos que sobreviven a un cierre: clases grabadas y archivos por indexar.

durable-agent anota cada paso. Si la PC se apaga a mitad, al volver no se repite lo hecho:
una clase ya transcrita no se transcribe otra vez y una entrega no se propone dos veces.
"""
from __future__ import annotations

import json
import logging
import threading
import uuid
from datetime import date
from pathlib import Path
from typing import Any

from durable_agent import Context, Engine, Journal, StepFailed, ToolError, tool

from neo import config
from neo.store import Store
from neo.study.library import Library

log = logging.getLogger("neo.jobs")

TRANSCRIPTS = {".vtt", ".srt", ".json", ".txt"}
AUDIO = {".wav", ".mp3", ".m4a", ".mp4", ".mkv", ".ogg", ".flac", ".webm"}


class Jobs:
    def __init__(self, store: Store, library: Any = None, journal: Journal | None = None,
                 engine: Engine | None = None) -> None:
        self.store = store
        self._library = library
        self.journal = journal or Journal(config.JOBS_DB)
        self.engine = engine or Engine(self.journal)
        self._lock = threading.Lock()
        self._wake = threading.Event()
        self._stop = False

        @tool("none")
        def transcribe(file: str) -> list[dict]:
            """Repetirlo solo cuesta tiempo. En CPU: la GPU es de la voz."""
            from class_scribe.transcribe import transcribe as listen
            from class_scribe.transcript import load

            path = Path(file)
            if not path.exists():
                raise ToolError(f"ya no está el archivo {path.name}")
            lines = load(str(path)) if path.suffix.lower() in TRANSCRIPTS else \
                listen(str(path), config.CLASS_WHISPER_MODEL, config.WHISPER_LANGUAGE)
            return [{"start": x.start, "text": x.text, "speaker": x.speaker} for x in lines]

        @tool("keyed")
        def propose(course: str, title: str, due: str, kind: str, source: str, key: str) -> int:
            """La clave es el contenido (Store.add_deadline): pedirlo dos veces deja una."""
            return self.store.add_deadline(title, date.fromisoformat(due), course, kind, source, "proposed")

        @tool("keyed")
        def index(file: str, course: str, key: str) -> bool:
            """La clave es el SHA del archivo: si ya está igual, no hace nada."""
            from study_tutor.extract import Unreadable

            try:
                return self.library.add(Path(file), course)
            except (Unreadable, OSError) as e:
                raise ToolError(str(e)) from e

        self.transcribe, self.propose, self.index = transcribe, propose, index

    @property
    def library(self) -> Library:
        with self._lock:  # la piden el panel y los trabajos desde hilos distintos
            if self._library is None:
                self._library = Library()
            return self._library

    # ---------- pedir ----------
    def add_class(self, file: Path, course: str, day: date) -> str:
        if file.suffix.lower() not in TRANSCRIPTS | AUDIO:
            raise ValueError(f"no sé leer {file.suffix or 'ese archivo'}")
        return self._create({"kind": "class", "file": str(file), "course": course, "day": day.isoformat()})

    def add_folder(self, folder: Path, course: str = "") -> str:
        from study_tutor.extract import KINDS

        if not folder.is_dir():
            raise ValueError("esa carpeta no existe")
        files = sorted(str(p) for p in folder.rglob("*")
                       if p.suffix.lower() in KINDS and not p.name.startswith(("~$", ".")))
        if not files:
            raise ValueError("no hay archivos que pueda leer en esa carpeta")
        return self._create({"kind": "folder", "files": files, "course": course or folder.name})

    def _create(self, given: dict) -> str:
        run = self.journal.create(given, f"{given['kind']}-{uuid.uuid4().hex[:10]}")
        self._wake.set()
        return run

    def list(self) -> list[dict]:
        out = []
        for run in self.journal.runs()[:50]:
            given = json.loads(run["input"])
            steps = self.journal.steps(run["id"])
            out.append({
                "id": run["id"], "kind": given["kind"], "course": given["course"], "status": run["status"],
                "name": Path(given["file"]).name if "file" in given else f"{len(given['files'])} archivos",
                "steps": sum(s["status"] in ("done", "failed") for s in steps),
                "result": json.loads(run["output"]) if run["output"] else None,
            })
        return out

    # ---------- hacer ----------
    def code(self, ctx: Context, given: dict) -> dict:
        return self._class(ctx, given) if given["kind"] == "class" else self._folder(ctx, given)

    def _class(self, ctx: Context, given: dict) -> dict:
        from class_scribe.extract import extract
        from class_scribe.transcript import Line

        lines = [Line(**x) for x in ctx.tool(self.transcribe, {"file": given["file"]})]
        items = extract(lines, date.fromisoformat(given["day"]))
        found = [i for i in items if i.due and i.kind in ("task", "evaluation")]
        for item in found:
            ctx.tool(self.propose, {
                "course": given["course"], "title": item.text, "due": item.due.isoformat(),
                "kind": "examen" if {"exam", "quiz"} & set(item.tags) else "entrega",
                "source": f"{Path(given['file']).name}, minuto {item.stamp}",
            })
        undated = [f"{i.stamp} {i.text}" for i in items if i.kind == "task" and not i.due]
        return {"lines": len(lines), "proposed": len(found), "undated": undated[:20]}

    def _folder(self, ctx: Context, given: dict) -> dict:
        _ = self.library  # sin el modelo de búsqueda no hay nada que hacer: falla aquí, una vez
        added, same, failed = 0, 0, []
        for file in given["files"]:
            try:
                if ctx.tool(self.index, {"file": file, "course": given["course"]}):
                    added += 1
                else:
                    same += 1
            except StepFailed as e:
                failed.append(f"{Path(file).name}: {e}")
        return {"added": added, "same": same, "failed": failed}

    def work(self) -> None:
        for run, status in self.engine.work_all(self.code).items():
            log.info("Trabajo %s: %s", run, status)
            if status == "failed":
                self.store.error("job", f"{run}: {self.journal.get(run)['output']}")

    def forever(self) -> None:
        while not self._stop:
            try:
                self.work()
            except Exception as e:  # noqa: BLE001
                log.exception("Error en un trabajo")
                self.store.error("job", f"{type(e).__name__}: {e}")
            self._wake.wait(10)
            self._wake.clear()

    def stop(self) -> None:
        self._stop = True
        self._wake.set()
