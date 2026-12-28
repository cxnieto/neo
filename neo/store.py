"""``neo.db``: qué pidió Mr. C, cuánto tardó cada etapa, cómo salió y qué tiene que entregar.

La escribe el proceso de voz y la lee el panel, cada uno con su conexión (WAL). El texto de
lo que no va dirigido a NEO nunca llega aquí.
"""
from __future__ import annotations

import hashlib
import math
import sqlite3
import threading
from collections import Counter
from collections.abc import Iterable
from datetime import date, datetime, timedelta
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any

from neo import config
from neo.text import normalize

SCHEMA = """
CREATE TABLE IF NOT EXISTS turns (
    id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT NOT NULL, source TEXT NOT NULL, text TEXT NOT NULL,
    route TEXT NOT NULL, action TEXT NOT NULL, outcome TEXT NOT NULL, reason TEXT NOT NULL, detail TEXT NOT NULL,
    router TEXT, confidence REAL, early INTEGER NOT NULL DEFAULT 0, suspect INTEGER NOT NULL DEFAULT 0,
    review INTEGER, note TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS turns_at ON turns (at);
CREATE TABLE IF NOT EXISTS spans (
    turn INTEGER NOT NULL REFERENCES turns(id) ON DELETE CASCADE, stage TEXT NOT NULL, ms INTEGER NOT NULL,
    PRIMARY KEY (turn, stage)
);
CREATE TABLE IF NOT EXISTS errors (
    id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT NOT NULL, stage TEXT NOT NULL, detail TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS deadlines (
    id INTEGER PRIMARY KEY AUTOINCREMENT, key TEXT NOT NULL UNIQUE, course TEXT NOT NULL, kind TEXT NOT NULL,
    title TEXT NOT NULL, due TEXT NOT NULL, status TEXT NOT NULL, source TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS deadlines_due ON deadlines (due);
CREATE TABLE IF NOT EXISTS routines (
    id INTEGER PRIMARY KEY, name TEXT NOT NULL, key TEXT NOT NULL UNIQUE, steps TEXT NOT NULL,
    at TEXT NOT NULL DEFAULT '', days TEXT NOT NULL DEFAULT '', ran TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS focus (
    id INTEGER PRIMARY KEY, start TEXT NOT NULL, minutes INTEGER NOT NULL, what TEXT NOT NULL DEFAULT '',
    spent INTEGER NOT NULL DEFAULT 0, closed INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS notes (
    id INTEGER PRIMARY KEY, at TEXT NOT NULL, text TEXT NOT NULL, done INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS snippets (
    id INTEGER PRIMARY KEY, name TEXT NOT NULL, key TEXT NOT NULL UNIQUE, text TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS words (id INTEGER PRIMARY KEY, heard TEXT NOT NULL UNIQUE, means TEXT NOT NULL);
"""
# Por qué falló un turno. "" = no falló o no se sabe.
REASONS = ("", "corte", "transcripcion", "activacion", "ruta", "dato", "llm", "herramienta", "voz", "permiso",
           "sin_respuesta")
OUTCOMES = ("ok", "error", "denied", "cancelled", "pending")
STATUSES = ("proposed", "confirmed", "done", "discarded")
REPEAT_SECONDS = 30


def _now() -> str:
    return datetime.now().isoformat(timespec="milliseconds")


def percentile(values: Iterable[float], q: float) -> float | None:
    """Percentil por rango más cercano: siempre es un valor que de verdad se midió."""
    ordered = sorted(values)
    if not ordered:
        return None
    return ordered[max(0, math.ceil(len(ordered) * q / 100) - 1)]


class Store:
    def __init__(self, path: str | Path | None = None) -> None:
        path = Path(path or config.NEO_DB)
        path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._db = sqlite3.connect(path, check_same_thread=False, isolation_level=None, timeout=10)
        self._db.row_factory = sqlite3.Row
        self._db.execute("PRAGMA journal_mode = WAL")
        self._db.execute("PRAGMA synchronous = NORMAL")
        self._db.execute("PRAGMA foreign_keys = ON")
        self._db.executescript(SCHEMA)

    def rows(self, sql: str, *values: Any) -> list[dict]:
        with self._lock:
            return [dict(r) for r in self._db.execute(sql, values)]

    def run(self, sql: str, *values: Any) -> sqlite3.Cursor:
        return self._write(sql, *values)

    def restore(self, table: str, rows: list[dict]) -> None:
        """Deja una tabla como estaba. La usa "deshaz eso"; ``table`` nunca viene de fuera."""
        with self._lock:
            self._db.execute("BEGIN IMMEDIATE")
            try:
                self._db.execute(f"DELETE FROM {table}")
                for row in rows:
                    self._db.execute(f"INSERT INTO {table} ({', '.join(row)}) VALUES ({', '.join('?' * len(row))})",
                                     tuple(row.values()))
                self._db.execute("COMMIT")
            except BaseException:
                self._db.execute("ROLLBACK")
                raise

    def _write(self, sql: str, *values: Any) -> sqlite3.Cursor:
        with self._lock:
            return self._db.execute(sql, values)

    def close(self) -> None:
        with self._lock:
            self._db.close()

    # ---------- turnos ----------
    def add_turn(self, turn: dict[str, Any], spans: dict[str, int]) -> int:
        """Guarda un turno. Si cancela o repite el anterior, ese queda como sospechoso."""
        fields = {"at": _now(), "source": "voice", "text": "", "route": "", "action": "", "outcome": "ok",
                  "reason": "", "detail": "", "router": None, "confidence": None, "early": 0} | turn
        with self._lock:
            self._suspect_previous(fields)
            names = ", ".join(fields)
            marks = ", ".join("?" * len(fields))
            number = self._write(f"INSERT INTO turns ({names}) VALUES ({marks})", *fields.values()).lastrowid
            for stage, ms in spans.items():
                self._write("INSERT INTO spans VALUES (?, ?, ?)", number, stage, round(ms))
        return number

    def _suspect_previous(self, new: dict[str, Any]) -> None:
        last = self.rows("SELECT id, at, text, route FROM turns ORDER BY id DESC LIMIT 1")
        if not last or last[0]["route"] in ("confirm", "panic"):
            return
        gap = datetime.fromisoformat(new["at"]) - datetime.fromisoformat(last[0]["at"])
        if gap > timedelta(seconds=REPEAT_SECONDS):
            return
        same = SequenceMatcher(None, normalize(last[0]["text"]), normalize(new["text"])).ratio() > 0.8
        if same or new["route"] == "panic":
            self._write("UPDATE turns SET suspect = 1 WHERE id = ?", last[0]["id"])

    def review(self, turn: int, good: bool | None, reason: str = "", note: str = "") -> None:
        if reason not in REASONS:
            raise ValueError(f"motivo desconocido: {reason}")
        value = None if good is None else int(good)
        if not self._write("UPDATE turns SET review = ?, reason = CASE WHEN ? = '' THEN reason ELSE ? END, note = ? "
                           "WHERE id = ?", value, reason, reason, note[:500], turn).rowcount:
            raise KeyError(turn)

    def error(self, stage: str, detail: str) -> None:
        self._write("INSERT INTO errors (at, stage, detail) VALUES (?, ?, ?)", _now(), stage, detail[:500])

    def turns(self, limit: int = 100, before: int | None = None) -> list[dict]:
        found = self.rows("SELECT * FROM turns WHERE id < ? ORDER BY id DESC LIMIT ?", before or 1 << 62, limit)
        spans = self.rows("SELECT * FROM spans WHERE turn BETWEEN ? AND ?",
                          found[-1]["id"], found[0]["id"]) if found else []
        for t in found:
            t["spans"] = {s["stage"]: s["ms"] for s in spans if s["turn"] == t["id"]}
        return found

    def summary(self, days: int = 30) -> dict[str, Any]:
        """Lo que enseña el panel. Lo que nadie revisó se cuenta aparte, nunca como acierto."""
        since = (datetime.now() - timedelta(days=days)).isoformat()
        turns = self.rows("SELECT * FROM turns WHERE at >= ? ORDER BY id", since)
        spans = self.rows("SELECT t.route, s.stage, s.ms FROM spans s JOIN turns t ON t.id = s.turn "
                          "WHERE t.at >= ? AND t.source = 'voice'", since)
        stages: dict[str, dict[str, list[int]]] = {}
        for s in spans:
            for route in (s["route"], "all"):
                stages.setdefault(route, {}).setdefault(s["stage"], []).append(s["ms"])
        per_day: dict[str, Counter] = {}
        for t in turns:
            kind = "good" if t["review"] == 1 else "bad" if t["review"] == 0 or t["outcome"] == "error" else "unseen"
            per_day.setdefault(t["at"][:10], Counter())[kind] += 1
        reviewed = [t["review"] for t in turns if t["review"] is not None]
        failed = [t for t in turns if t["review"] == 0 or t["outcome"] == "error"]
        return {
            "turns": len(turns),
            "days": [{"day": d, "good": 0, "bad": 0, "unseen": 0} | dict(c) for d, c in sorted(per_day.items())],
            "reviewed": len(reviewed),
            "good": sum(reviewed),
            "outcomes": dict(Counter(t["outcome"] for t in turns)),
            "reasons": dict(Counter(t["reason"] or "sin_clasificar" for t in failed)),
            "latency": {route: {stage: {"n": len(v), "p50": percentile(v, 50), "p90": percentile(v, 90)}
                                for stage, v in by.items()} for route, by in stages.items()},
            "errors": self.rows("SELECT * FROM errors WHERE at >= ? ORDER BY id DESC LIMIT 30", since),
        }

    # ---------- entregas ----------
    def add_deadline(self, title: str, due: date, course: str = "", kind: str = "entrega", source: str = "voz",
                     status: str = "confirmed") -> int:
        """Pedir dos veces la misma entrega no la duplica: la clave sale de su contenido."""
        if status not in STATUSES:
            raise ValueError(f"estado desconocido: {status}")
        title, course = " ".join(title.split())[:300], " ".join(course.split())[:80]
        raw = "|".join((normalize(course), normalize(title), due.isoformat()))
        key = hashlib.sha256(raw.encode()).hexdigest()[:24]
        self._write("INSERT INTO deadlines (key, course, kind, title, due, status, source) VALUES (?, ?, ?, ?, ?, ?, ?)"
                    " ON CONFLICT (key) DO NOTHING", key, course, kind, title, due.isoformat(), status, source[:200])
        return self.rows("SELECT id FROM deadlines WHERE key = ?", key)[0]["id"]

    def set_deadline(self, number: int, **changes: str) -> None:
        if unknown := set(changes) - {"status", "due", "title", "course"}:
            raise ValueError(f"no se puede cambiar {', '.join(unknown)}")
        if changes.get("status", "done") not in STATUSES:
            raise ValueError("estado desconocido")
        if "due" in changes:
            changes["due"] = date.fromisoformat(changes["due"]).isoformat()
        sets = ", ".join(f"{name} = ?" for name in changes)
        if not self._write(f"UPDATE deadlines SET {sets} WHERE id = ?", *changes.values(), number).rowcount:
            raise KeyError(number)

    def deadlines(self, start: date | None = None, end: date | None = None,
                  status: tuple[str, ...] = ("confirmed",)) -> list[dict]:
        marks = ", ".join("?" * len(status))
        return self.rows(f"SELECT * FROM deadlines WHERE status IN ({marks}) AND due >= ? AND due <= ? "
                         "ORDER BY due, id", *status, (start or date.min).isoformat(), (end or date.max).isoformat())


def report(store: Store, days: int = 30) -> str:
    s = store.summary(days)
    if not s["turns"]:
        return "Sin turnos todavía."
    lines = [f"{s['turns']} turnos en {days} días · {s['good']}/{s['reviewed']} correctos de los revisados"]
    for route, stages in s["latency"].items():
        parts = [f"{stage} p50={v['p50']} p90={v['p90']} n={v['n']}" for stage, v in stages.items()]
        lines.append(f"  {route}: " + " · ".join(parts))
    return "\n".join(lines)


__all__ = ["OUTCOMES", "REASONS", "STATUSES", "Store", "percentile", "report"]
