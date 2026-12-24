"""Panel local. Solo escucha en 127.0.0.1 y rechaza lo que venga de otras páginas web."""
from __future__ import annotations

import re
from datetime import date
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from pydantic import BaseModel

from neo import config
from neo.audio import recordings
from neo.jobs import AUDIO, TRANSCRIPTS, Jobs
from neo.store import Store
from neo.study import agenda
from neo.study.calendar import ics

HERE = Path(__file__).parent
LOCAL = {"127.0.0.1", "localhost"}
MAX_UPLOAD = 2 * 1024**3
CSP = ("default-src 'none'; style-src 'unsafe-inline'; script-src 'self'; connect-src 'self'; media-src 'self'; "
       "img-src 'self' data:; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")


class Review(BaseModel):
    good: bool | None
    reason: str = ""
    note: str = ""


class Deadline(BaseModel):
    title: str
    due: date
    course: str = ""
    kind: str = "entrega"


class Change(BaseModel):
    status: str | None = None
    due: str | None = None
    title: str | None = None
    course: str | None = None


class Folder(BaseModel):
    path: str
    course: str = ""


def create_app(store: Store, jobs: Jobs) -> FastAPI:
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

    @app.middleware("http")
    async def only_this_computer(request: Request, call_next):
        """El Host frena el DNS rebinding; la cabecera propia obliga a otras páginas a pedir
        permiso por CORS, y aquí nadie se lo da."""
        host = (request.headers.get("host") or "").rsplit(":", 1)[0]
        foreign = request.headers.get("sec-fetch-site", "same-origin") not in ("same-origin", "none")
        writes = request.method not in ("GET", "HEAD")
        if host not in LOCAL or foreign or (writes and request.headers.get("x-neo") != "1"):
            return JSONResponse({"detail": "Solo desde el panel de esta PC"}, 403)
        response = await call_next(request)
        response.headers["Content-Security-Policy"] = CSP
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.exception_handler(ValueError)
    async def bad(_request: Request, e: ValueError) -> JSONResponse:
        return JSONResponse({"detail": str(e)}, 400)

    @app.exception_handler(KeyError)
    async def missing(_request: Request, _e: KeyError) -> JSONResponse:
        return JSONResponse({"detail": "No existe"}, 404)

    @app.get("/")
    def page() -> FileResponse:
        return FileResponse(HERE / "index.html")

    @app.get("/panel.js")
    def script() -> FileResponse:
        return FileResponse(HERE / "panel.js", media_type="text/javascript")

    @app.get("/api/summary")
    def summary(days: int = 30) -> dict[str, Any]:
        return store.summary(max(1, min(days, 365)))

    @app.get("/api/turns")
    def turns(before: int | None = None, limit: int = 50) -> list[dict]:
        found = store.turns(max(1, min(limit, 200)), before)
        for t in found:
            t["audio"] = recordings.path(t["id"]).exists()
        return found

    @app.get("/api/turns/{turn}/audio")
    def audio(turn: int) -> FileResponse:
        if not (path := recordings.path(turn)).exists():
            raise KeyError(turn)
        return FileResponse(path, media_type="audio/wav")

    @app.post("/api/turns/{turn}/review")
    def review(turn: int, body: Review) -> dict:
        store.review(turn, body.good, body.reason, body.note)
        return {"ok": True}

    @app.get("/api/deadlines")
    def deadlines() -> dict[str, list[dict]]:
        return {"proposed": store.deadlines(status=("proposed",)),
                "confirmed": agenda.upcoming(store, date.min, date.max)}

    @app.post("/api/deadlines")
    def add_deadline(body: Deadline) -> dict:
        if not body.title.strip():
            raise ValueError("la entrega necesita un título")
        return {"id": store.add_deadline(body.title, body.due, body.course, body.kind, "panel")}

    @app.patch("/api/deadlines/{number}")
    def change_deadline(number: int, body: Change) -> dict:
        changes = body.model_dump(exclude_none=True)
        if not changes:
            raise ValueError("no hay nada que cambiar")
        store.set_deadline(number, **changes)
        return {"ok": True}

    @app.get("/calendar.ics")
    def calendar() -> Response:
        return Response(ics(store.deadlines()), media_type="text/calendar",
                        headers={"Content-Disposition": 'attachment; filename="neo.ics"'})

    @app.get("/api/jobs")
    def list_jobs() -> list[dict]:
        return jobs.list()

    @app.put("/api/classes/{name}")
    async def add_class(name: str, request: Request, course: str, day: date) -> dict:
        safe = re.sub(r"[^\w. -]", "_", Path(name.replace("\\", "/")).name).lstrip(".")
        if Path(safe).suffix.lower() not in AUDIO | TRANSCRIPTS:
            raise ValueError("sube un audio, un video o una transcripción (.vtt, .srt, .txt)")
        if not course.strip():
            raise ValueError("¿de qué materia es?")
        folder = Path(config.RECORDINGS_DIR)
        folder.mkdir(parents=True, exist_ok=True)
        target, n = folder / f"{day.isoformat()} {safe}", 1
        while target.exists():
            target, n = folder / f"{day.isoformat()} {n} {safe}", n + 1
        size, part = 0, target.with_name(target.name + ".part")
        try:
            with part.open("wb") as out:
                async for chunk in request.stream():
                    size += len(chunk)
                    if size > MAX_UPLOAD:
                        raise ValueError("pesa más de 2 GB")
                    out.write(chunk)
            if not size:
                raise ValueError("el archivo está vacío")
            part.rename(target)
        finally:
            part.unlink(missing_ok=True)
        return {"id": jobs.add_class(target, course.strip(), day)}

    @app.get("/api/library")
    def documents() -> list[dict]:
        if jobs._library is None and not Path(config.LIBRARY_DB).exists():
            return []  # no descargar el modelo solo por mirar la lista
        return jobs.library.documents()

    @app.post("/api/library")
    def add_folder(body: Folder) -> dict:
        return {"id": jobs.add_folder(Path(body.path.strip().strip('"')), body.course.strip())}

    @app.delete("/api/library/{name:path}")
    def remove_document(name: str) -> dict:
        if not jobs.library.remove(name):
            raise KeyError(name)
        return {"ok": True}

    return app
