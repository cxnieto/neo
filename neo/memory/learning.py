from __future__ import annotations

import json
import logging
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Any

from neo import config
from neo.text import normalize

log = logging.getLogger("neo.learning")

_SCHEMA = """
CREATE TABLE IF NOT EXISTS experiences (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    request    TEXT NOT NULL,
    plan       TEXT NOT NULL,
    outcome    TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS aliases (
    phrase     TEXT PRIMARY KEY,
    target     TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
"""

_ARTICLES = {"el", "la", "los", "las", "un", "una", "mi", "mis"}
_STOPWORDS = {
    "de", "la", "el", "que", "y", "a", "en", "un", "una", "por", "con", "me",
    "mi", "lo", "los", "las", "para", "al", "se", "su", "le", "es", "tu",
}


def _alias_key(text: str) -> str:
    words = normalize(text).split()
    while words and words[0] in _ARTICLES:
        words = words[1:]
    return " ".join(words)


def _tokens(text: str) -> set[str]:
    return {w for w in normalize(text).split() if len(w) > 2 and w not in _STOPWORDS}


def _render_plan(plan_json: str) -> str:
    try:
        steps = json.loads(plan_json)
    except (json.JSONDecodeError, TypeError):
        return ""
    parts: list[str] = []
    for step in steps:
        name = step.get("name", "")
        args = step.get("args") or {}
        inner = ", ".join(f"{k}={v}" for k, v in args.items())
        parts.append(f"{name}({inner})")
    return ", ".join(parts)


class Learning:
    """Experiencias (qué plan funcionó) + alias explícitos. SQLite local."""

    def __init__(self, db_path: str | Path | None = None) -> None:
        self.db_path = Path(db_path or config.LEARNING_DB)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as conn:
            conn.executescript(_SCHEMA)

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    # ---------- experiencias ----------
    def record(self, request: str, steps: list[dict[str, Any]], outcome: str) -> None:
        request = " ".join((request or "").split()).strip()
        if not request or not steps:
            return
        plan = json.dumps(steps, ensure_ascii=False)
        with closing(self._connect()) as conn:
            conn.execute(
                "INSERT INTO experiences (request, plan, outcome) VALUES (?, ?, ?)",
                (request, plan, outcome),
            )
            conn.commit()

    def hints_for(self, request: str, k: int | None = None) -> str:
        k = k or config.LEARNING_HINTS
        wanted = _tokens(request)
        if not wanted:
            return ""
        with closing(self._connect()) as conn:
            rows = conn.execute(
                "SELECT request, plan FROM experiences WHERE outcome = 'ok' ORDER BY id DESC"
            ).fetchall()

        scored: list[tuple[int, str, str]] = []
        seen: set[str] = set()
        for row in rows:
            req = row["request"]
            key = normalize(req)
            if key in seen:
                continue
            score = len(wanted & _tokens(req))
            if score:
                seen.add(key)
                scored.append((score, req, row["plan"]))

        scored.sort(key=lambda t: t[0], reverse=True)
        top = scored[:k]
        if not top:
            return ""
        lines = "\n".join(f"- «{req}» → {_render_plan(plan)}" for _, req, plan in top)
        return (
            "Ejemplos de lo que a Mr. C le funcionó antes (si el pedido se parece, "
            "imítalos llamando esas herramientas):\n" + lines
        )

    # ---------- alias ----------
    def add_alias(self, phrase: str, target: str) -> bool:
        key = _alias_key(phrase)
        target = " ".join((target or "").split()).strip()
        if not key or not target:
            return False
        with closing(self._connect()) as conn:
            conn.execute(
                "INSERT OR REPLACE INTO aliases (phrase, target) VALUES (?, ?)",
                (key, target),
            )
            conn.commit()
        return True

    def resolve_alias(self, phrase: str) -> str | None:
        key = _alias_key(phrase)
        if not key:
            return None
        with closing(self._connect()) as conn:
            row = conn.execute(
                "SELECT target FROM aliases WHERE phrase = ?", (key,)
            ).fetchone()
        return row["target"] if row else None

    def forget_alias(self, phrase: str) -> bool:
        key = _alias_key(phrase)
        if not key:
            return False
        with closing(self._connect()) as conn:
            cur = conn.execute("DELETE FROM aliases WHERE phrase = ?", (key,))
            conn.commit()
            return cur.rowcount > 0


# ---------- instancia compartida + API tolerante a fallos ----------

_INSTANCE: Learning | None = None


def get() -> Learning | None:
    global _INSTANCE
    if not config.LEARNING_ENABLED:
        return None
    if _INSTANCE is None:
        try:
            _INSTANCE = Learning()
        except Exception:  # noqa: BLE001
            log.exception("No pude abrir el aprendizaje")
            return None
    return _INSTANCE


def record(request: str, steps: list[dict[str, Any]], outcome: str) -> None:
    learn = get()
    if learn is None:
        return
    try:
        learn.record(request, steps, outcome)
    except Exception:  # noqa: BLE001
        log.exception("Error registrando experiencia")


def hints_for(request: str) -> str:
    learn = get()
    if learn is None:
        return ""
    try:
        return learn.hints_for(request)
    except Exception:  # noqa: BLE001
        log.exception("Error armando hints de aprendizaje")
        return ""


def add_alias(phrase: str, target: str) -> str:
    learn = get()
    if learn is None:
        return "Mi aprendizaje está desconectado ahora mismo, Mr. C."
    try:
        if learn.add_alias(phrase, target):
            return f"Aprendido: cuando digas {phrase}, abriré {target}."
        return "No entendí el alias, Mr. C."
    except Exception:  # noqa: BLE001
        log.exception("Error guardando alias")
        return "No pude guardar el alias, Mr. C."


def forget_alias(phrase: str) -> str:
    learn = get()
    if learn is None:
        return "Mi aprendizaje está desconectado ahora mismo, Mr. C."
    try:
        if learn.forget_alias(phrase):
            return "Listo, olvidé ese alias, Mr. C."
        return f"No tenía un alias para {phrase}, Mr. C."
    except Exception:  # noqa: BLE001
        log.exception("Error olvidando alias")
        return "No pude hacerlo, Mr. C."


def resolve_alias(phrase: str) -> str | None:
    learn = get()
    if learn is None:
        return None
    try:
        return learn.resolve_alias(phrase)
    except Exception:  # noqa: BLE001
        log.exception("Error resolviendo alias")
        return None
