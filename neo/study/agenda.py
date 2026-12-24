"""Entregas y exámenes por voz: "¿qué tengo que entregar esta semana?", "el parcial de Redes es
el viernes". Las fechas las entiende class-scribe; los exámenes también salen de study-tutor.
"""
from __future__ import annotations

import logging
import os
import re
import sqlite3
from contextlib import closing
from datetime import date, timedelta
from pathlib import Path

from neo.brain.intents import _DIAS, _MESES, Command
from neo.store import Store
from neo.text import join_es, normalize, strip_courtesy

log = logging.getLogger("neo.agenda")

_KINDS = {"parcial": "examen", "examen": "examen", "quiz": "quiz", "prueba": "quiz", "entrega": "entrega",
          "tarea": "entrega", "proyecto": "proyecto", "presentacion": "presentación", "exposicion": "presentación",
          "informe": "entrega", "ensayo": "entrega", "laboratorio": "entrega"}
_KIND = "|".join(_KINDS)
_ASK = re.compile(r"\b(que|cual(?:es)?|dime|lee(me)?|hay|tengo)\b.*\b(entregar|entregas?|pendientes?|tareas?"
                  r"|examen(es)?|parcial(es)?|quiz|agenda)\b")
_WHEN = re.compile(rf"\b(cuando|que dia|para cuando)\b.*\b({_KIND})\b(?:.*?\b(?:de|del)\b (.+))?")
_ADD = re.compile(rf"^(?:anota|apunta|agrega|agenda|registra|recuerda|guarda)(?:me)?\b.*\b({_KIND})\b")
_DONE = re.compile(rf"^(?:ya )?(?:entregue|hice|termine|complete)\b.*?\b({_KIND})\b(?:.*?\b(?:de|del)\b (.+))?")


def study_tutor_db() -> Path:
    base = os.environ.get("STUDY_TUTOR_DATA")
    if base:
        return Path(base) / "study.db"
    return Path(os.environ.get("LOCALAPPDATA") or Path.home() / ".local/share") / "study-tutor" / "study.db"


def exams(path: Path | None = None) -> list[dict]:
    """Los exámenes puestos en study-tutor. Solo lee: esa base es de la otra aplicación."""
    path = path or study_tutor_db()
    if not path.exists():
        return []
    try:
        with closing(sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True, timeout=2)) as db:
            rows = db.execute("SELECT name, exam FROM subjects WHERE exam IS NOT NULL").fetchall()
    except sqlite3.Error:
        log.warning("No pude leer study-tutor", exc_info=True)
        return []
    return [{"id": None, "course": name, "kind": "examen", "title": f"Examen de {name}", "due": day,
             "status": "confirmed", "source": "study-tutor"} for name, day in rows]


def upcoming(store: Store, start: date, end: date) -> list[dict]:
    own = store.deadlines(start, end)
    known = {(normalize(d["course"]), d["due"]) for d in own if d["kind"] == "examen"}
    more = [e for e in exams() if start.isoformat() <= e["due"] <= end.isoformat()
            and (normalize(e["course"]), e["due"]) not in known]
    return sorted(own + more, key=lambda d: d["due"])


def say_day(due: str, today: date) -> str:
    d = date.fromisoformat(due)
    ahead = (d - today).days
    if ahead in (0, 1, 2):
        return ("hoy", "mañana", "pasado mañana")[ahead]
    name = _DIAS[d.weekday()].replace("miercoles", "miércoles").replace("sabado", "sábado")
    return f"el {name} {d.day}" + ("" if 0 < ahead < 7 else f" de {_MESES[d.month - 1]}")


def _span(n: str, today: date) -> tuple[date, date, str]:
    if "pasado manana" in n:
        return today + timedelta(2), today + timedelta(2), "pasado mañana"
    if "manana" in n:
        return today + timedelta(1), today + timedelta(1), "mañana"
    if "hoy" in n:
        return today, today, "hoy"
    sunday = today + timedelta(6 - today.weekday())
    if re.search(r"(proxima|siguiente) semana|semana que viene", n):
        return sunday + timedelta(1), sunday + timedelta(7), "la próxima semana"
    if "semana" in n:
        return today, sunday, "esta semana"
    if "mes" in n.split():
        return today, today + timedelta(30), "en los próximos 30 días"
    return today, today + timedelta(14), "en las próximas dos semanas"


def _list(store: Store, n: str, today: date) -> str:
    start, end, words = _span(n, today)
    only = {"examen", "quiz"} if re.search(r"\b(examen(es)?|parcial(es)?|quiz)\b", n) else None
    found = [d for d in upcoming(store, start, end) if only is None or d["kind"] in only]
    if not found:
        waiting = len(store.deadlines(status=("proposed",)))
        extra = f" Tienes {waiting} por confirmar en el panel." if waiting else ""
        return f"No tienes {'exámenes' if only else 'entregas'} {words}, Mr. C.{extra}"
    parts = [f"{d['title']}, {say_day(d['due'], today)}" for d in found[:5]]
    rest = f" Y {len(found) - 5} más en el panel." if len(found) > 5 else ""
    return f"{'Tienes' if len(found) > 1 else 'Solo tienes'} {join_es(parts)}.{rest}"


def _matching(rows: list[dict], kind: str, about: str) -> list[dict]:
    words = [w for w in normalize(about).strip(" ?.!").split() if len(w) > 2]
    kinds = {"examen", "quiz"} if _KINDS[kind] in ("examen", "quiz") else set(_KINDS.values()) - {"examen", "quiz"}
    return [d for d in rows if d["kind"] in kinds
            and all(w in normalize(f"{d['course']} {d['title']}") for w in words)]


def _when(store: Store, kind: str, about: str, today: date) -> str:
    found = _matching(upcoming(store, today, date.max), kind, about)
    if not found:
        return f"No tengo fecha para {'ese ' + kind if not about else kind + ' de ' + about.strip(' ?.!')}, Mr. C."
    return f"{found[0]['title']}: {say_day(found[0]['due'], today)}."


def _course(raw: str, kind: str) -> str:
    """"el parcial de Redes es el viernes" -> "Redes"."""
    m = re.search(rf"{kind}\w*\s+(?:de|del)\s+(?:la\s+|el\s+)?(.+?)(?=\s+(?:es|para|sera|será|el|en|hoy|mañana|manana|"
                  r"pasado|antes|a|que)\b|[,.]|$)", raw, re.IGNORECASE)
    return m.group(1).strip() if m else ""


def _add(store: Store, raw: str, kind: str, today: date) -> str:
    from class_scribe.dates import find_dates

    dates = find_dates(raw, today)
    if not dates:
        return "¿Para qué día es, Mr. C? Dímelo todo junto, por ejemplo: anota que el parcial de Redes es el viernes."
    due, _ = dates[0]
    # "exposición" con tilde: se busca en el original una letra acentuada en su lugar.
    accented = re.sub("[aeiou]", lambda v: f"[{v[0]}{dict(a='á', e='é', i='í', o='ó', u='ú')[v[0]]}]", kind)
    course = _course(raw, accented)
    title = f"{kind.replace('cion', 'ción').capitalize()}{' de ' + course if course else ''}"
    store.add_deadline(title, due, course, _KINDS[kind])
    return f"Anotado: {title}, {say_day(due.isoformat(), today)}."


def _done(store: Store, kind: str, about: str) -> str:
    found = _matching(store.deadlines(), kind, about)
    if len(found) != 1:
        return ("No encuentro esa entrega, Mr. C." if not found
                else f"Tienes {len(found)} parecidas, Mr. C. Márcala en el panel.")
    store.set_deadline(found[0]["id"], status="done")
    return f"Bien. {found[0]['title']}, hecho."


def parse(text: str, store: Store, today: date | None = None) -> Command | None:
    """La orden de agenda, o None. Leer no cambia nada; escribir solo pasa al ejecutar ``run``."""
    today = today or date.today()
    raw = strip_courtesy(text)
    n = normalize(raw).strip("?!. ")
    if n.startswith(("recuerda", "guarda")):
        from class_scribe.dates import find_dates

        # Sirven para muchas cosas: solo son agenda si traen fecha, y "en 10 minutos" es un recordatorio.
        if re.search(r"\ben \d+ (segundos?|minutos?|horas?)\b", n) or not find_dates(raw, today):
            return None
    if m := _ADD.search(n):
        return Command("do", lambda: _add(store, raw, m.group(1), today))
    if m := _DONE.search(n):
        return Command("do", lambda: _done(store, m.group(1), m.group(2) or ""))
    if m := _WHEN.search(n):
        return Command("do", lambda: _when(store, m.group(2), m.group(3) or "", today))
    if _ASK.search(n):
        return Command("do", lambda: _list(store, n, today))
    return None
