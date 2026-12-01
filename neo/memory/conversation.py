from __future__ import annotations

import logging
import sqlite3
from contextlib import closing
from pathlib import Path

from neo import config

log = logging.getLogger("neo.conversation")

_SCHEMA = """
CREATE TABLE IF NOT EXISTS turns (
    id      INTEGER PRIMARY KEY AUTOINCREMENT,
    role    TEXT NOT NULL,
    content TEXT NOT NULL,
    ts      TEXT NOT NULL DEFAULT (datetime('now'))
);
"""


class Conversation:
    """Historial conversacional persistente (SQLite, 100% local).

    Da continuidad entre sesiones: al arrancar, el cerebro recupera los últimos
    turnos para no empezar en blanco cada vez. Mismo patrón que ``memory.py``:
    una conexión por operación para no atar la base a un hilo concreto.
    """

    def __init__(self, db_path: str | Path | None = None) -> None:
        self.db_path = Path(db_path or config.CONVERSATION_DB)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as conn:
            conn.executescript(_SCHEMA)

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def append(self, role: str, content: str) -> None:
        content = (content or "").strip()
        if role not in ("user", "assistant") or not content:
            return
        with closing(self._connect()) as conn:
            conn.execute(
                "INSERT INTO turns (role, content) VALUES (?, ?)", (role, content)
            )
            conn.commit()

    def recent(self, limit: int) -> list[dict[str, str]]:
        """Últimos ``limit`` turnos en orden cronológico (rol/content)."""
        if limit <= 0:
            return []
        with closing(self._connect()) as conn:
            rows = conn.execute(
                "SELECT role, content FROM turns ORDER BY id DESC LIMIT ?", (int(limit),)
            ).fetchall()
        rows.reverse()
        return [{"role": r["role"], "content": r["content"]} for r in rows]

    def prune(self, keep: int) -> int:
        """Conserva solo los ``keep`` turnos más recientes. Devuelve cuántos borró."""
        if keep <= 0:
            return 0
        with closing(self._connect()) as conn:
            cur = conn.execute(
                "DELETE FROM turns WHERE id NOT IN "
                "(SELECT id FROM turns ORDER BY id DESC LIMIT ?)",
                (int(keep),),
            )
            conn.commit()
            return cur.rowcount or 0

    def clear(self) -> None:
        with closing(self._connect()) as conn:
            conn.execute("DELETE FROM turns")
            conn.commit()


# ---------- instancia compartida (tolerante a fallos) ----------

_INSTANCE: Conversation | None = None


def get() -> Conversation | None:
    """Devuelve el historial compartido, o None si está deshabilitado o falla."""
    global _INSTANCE
    if not config.CONVERSATION_ENABLED:
        return None
    if _INSTANCE is None:
        try:
            _INSTANCE = Conversation()
        except Exception:  # noqa: BLE001
            log.exception("No pude abrir el historial conversacional")
            return None
    return _INSTANCE


def reset() -> None:
    """Olvida la instancia compartida (para tests / cambio de ruta)."""
    global _INSTANCE
    _INSTANCE = None


def load_recent() -> list[dict[str, str]]:
    convo = get()
    if convo is None:
        return []
    try:
        return convo.recent(config.CONVERSATION_TURNS)
    except Exception:  # noqa: BLE001
        log.exception("Error cargando turnos recientes")
        return []


def record(role: str, content: str) -> None:
    convo = get()
    if convo is None:
        return
    try:
        convo.append(role, content)
        # Recorte perezoso: deja un margen sobre lo que se recarga.
        convo.prune(config.CONVERSATION_TURNS * config.CONVERSATION_KEEP_FACTOR)
    except Exception:  # noqa: BLE001
        log.exception("Error guardando un turno de conversación")
