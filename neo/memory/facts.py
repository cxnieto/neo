from __future__ import annotations

import logging
import sqlite3
from collections.abc import Iterable
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

from neo import config
from neo.text import normalize

log = logging.getLogger("neo.memory")

_SCHEMA = """
CREATE TABLE IF NOT EXISTS facts (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    content    TEXT NOT NULL,
    category   TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT
);
"""


@dataclass
class Fact:
    id: int
    content: str
    category: str | None
    created_at: str


class Memory:
    """Memoria persistente de hechos sobre Mr. C (SQLite, 100% local).

    Abre una conexión por operación: sqlite3 ata cada conexión a su hilo
    creador y NEO usa el almacén desde el hilo trabajador, así que reconectar
    cada vez evita el error de ``check_same_thread`` sin sincronización extra.
    """

    def __init__(self, db_path: str | Path | None = None) -> None:
        self.db_path = Path(db_path or config.MEMORY_DB)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as conn:
            conn.executescript(_SCHEMA)

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def add(self, text: str, category: str | None = None) -> int:
        content = " ".join(text.split()).strip()
        if not content:
            return 0
        target = normalize(content)
        with closing(self._connect()) as conn:
            for row in conn.execute("SELECT id, content FROM facts"):
                if normalize(row["content"]) == target:
                    return int(row["id"])  # ya lo recordaba: no dupliques
            cur = conn.execute(
                "INSERT INTO facts (content, category) VALUES (?, ?)",
                (content, category),
            )
            conn.commit()
            return int(cur.lastrowid)

    def all(self, limit: int | None = None) -> list[Fact]:
        sql = "SELECT id, content, category, created_at FROM facts ORDER BY id"
        if limit:
            sql += f" LIMIT {int(limit)}"
        with closing(self._connect()) as conn:
            return [
                Fact(int(r["id"]), r["content"], r["category"], r["created_at"])
                for r in conn.execute(sql)
            ]

    def forget(self, query: str) -> list[str]:
        q = normalize(query)
        if not q:
            return []
        removed: list[str] = []
        ids: list[int] = []
        with closing(self._connect()) as conn:
            for row in conn.execute("SELECT id, content FROM facts"):
                if q in normalize(row["content"]):
                    removed.append(row["content"])
                    ids.append(int(row["id"]))
            if ids:
                conn.executemany(
                    "DELETE FROM facts WHERE id = ?", [(i,) for i in ids]
                )
                conn.commit()
        return removed

    def remove(self, ids: Iterable[int]) -> None:
        with closing(self._connect()) as conn:
            conn.executemany("DELETE FROM facts WHERE id = ?", [(i,) for i in ids])
            conn.commit()

    def as_prompt_block(self, limit: int | None = None) -> str:
        facts = self.all(limit=limit or config.MEMORY_MAX_FACTS)
        if not facts:
            return ""
        lines = "\n".join(f"- {f.content}" for f in facts)
        return (
            "Esto es lo que sabes sobre Mr. C por memoria persistente "
            "(úsalo con naturalidad solo cuando venga al caso):\n" + lines
        )


# ---------- instancia compartida + API de voz (tolerante a fallos) ----------

_INSTANCE: Memory | None = None


def get() -> Memory | None:
    """Devuelve la memoria compartida, o None si está deshabilitada o falla."""
    global _INSTANCE
    if not config.MEMORY_ENABLED:
        return None
    if _INSTANCE is None:
        try:
            _INSTANCE = Memory()
        except Exception:  # noqa: BLE001
            log.exception("No pude abrir la memoria")
            return None
    return _INSTANCE


def remember(text: str) -> str:
    mem = get()
    if mem is None:
        return "Mi memoria está desconectada ahora mismo, Mr. C."
    try:
        mem.add(text)
        return "Lo recordaré, Mr. C."
    except Exception:  # noqa: BLE001
        log.exception("Error guardando un hecho")
        return "No pude guardarlo, Mr. C."


def forget(query: str) -> str:
    mem = get()
    if mem is None:
        return "Mi memoria está desconectada ahora mismo, Mr. C."
    try:
        removed = mem.forget(query)
    except Exception:  # noqa: BLE001
        log.exception("Error olvidando")
        return "No pude hacerlo, Mr. C."
    if not removed:
        return f"No tengo nada guardado sobre {query}, Mr. C."
    if len(removed) == 1:
        return "Listo, lo olvidé, Mr. C."
    return f"Olvidé {len(removed)} cosas al respecto, Mr. C."


def recall() -> str:
    mem = get()
    if mem is None:
        return "Mi memoria está desconectada ahora mismo, Mr. C."
    try:
        facts = mem.all(limit=config.MEMORY_MAX_FACTS)
    except Exception:  # noqa: BLE001
        log.exception("Error consultando la memoria")
        return "No pude consultar mi memoria, Mr. C."
    if not facts:
        return "Aún no tengo nada guardado sobre ti, Mr. C."
    # Se lee en voz alta: no recites 50 hechos. Lee unos pocos y resume el resto.
    shown = facts[: config.MEMORY_RECALL_SPOKEN]
    frase = "Esto es lo que recuerdo de ti: " + "; ".join(f.content for f in shown)
    extra = len(facts) - len(shown)
    if extra > 0:
        frase += f"; y {extra} cosa{'s' if extra != 1 else ''} más"
    return frase + "."


def prompt_block() -> str:
    """Bloque de hechos para inyectar en el system prompt. '' si vacío o falla."""
    mem = get()
    if mem is None:
        return ""
    try:
        return mem.as_prompt_block()
    except Exception:  # noqa: BLE001
        log.exception("Error armando el bloque de memoria")
        return ""
