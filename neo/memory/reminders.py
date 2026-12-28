from __future__ import annotations

import logging
import re
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path

from neo import config
from neo.text import digits, normalize

log = logging.getLogger("neo.reminders")

_SCHEMA = """
CREATE TABLE IF NOT EXISTS reminders (
    id      INTEGER PRIMARY KEY AUTOINCREMENT,
    text    TEXT NOT NULL,
    due     TEXT NOT NULL,
    done    INTEGER NOT NULL DEFAULT 0
);
"""


class Reminders:
    """Recordatorios con hora de vencimiento (SQLite local)."""

    def __init__(self, db_path: str | Path | None = None) -> None:
        self.db_path = Path(db_path or config.REMINDERS_DB)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as conn:
            conn.executescript(_SCHEMA)

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def add(self, text: str, due: datetime) -> int:
        with closing(self._connect()) as conn:
            cur = conn.execute(
                "INSERT INTO reminders (text, due) VALUES (?, ?)",
                (text.strip(), due.isoformat(timespec="seconds")),
            )
            conn.commit()
            return int(cur.lastrowid)

    def pending(self, until: datetime) -> list[dict]:
        with closing(self._connect()) as conn:
            return [dict(r) for r in conn.execute("SELECT id, text, due FROM reminders WHERE done = 0 AND due <= ? "
                                                  "ORDER BY due", (until.isoformat(timespec="seconds"),))]

    def due_now(self, now: datetime | None = None) -> list[str]:
        """Devuelve los recordatorios vencidos y los marca como entregados."""
        now = now or datetime.now()
        out: list[str] = []
        ids: list[int] = []
        with closing(self._connect()) as conn:
            for row in conn.execute("SELECT id, text, due FROM reminders WHERE done = 0"):
                try:
                    due = datetime.fromisoformat(row["due"])
                except ValueError:
                    continue
                if due <= now:
                    out.append(row["text"])
                    ids.append(int(row["id"]))
            if ids:
                conn.executemany("UPDATE reminders SET done = 1 WHERE id = ?", [(i,) for i in ids])
                conn.commit()
        return out


# ---------- parseo de "en N minutos/horas" ----------

_UNIT_SECONDS = {
    "segundo": 1, "segundos": 1,
    "minuto": 60, "minutos": 60,
    "hora": 3600, "horas": 3600,
}


def parse_delay(text: str) -> tuple[float, str] | None:
    """De 'recuérdame en 10 minutos sacar la ropa' -> (600.0, 'sacar la ropa')."""
    n = digits(normalize(text))
    m = re.search(r"\ben\s+(\d+)\s+(segundos?|minutos?|horas?)\b", n)
    if not m:
        return None
    qty = int(m.group(1))
    unit = m.group(2)
    seconds = qty * _UNIT_SECONDS.get(unit, 60)
    # El "qué" recordar es lo que sigue a la unidad de tiempo en el texto original.
    tail = re.split(rf"\b{unit}\b", text, maxsplit=1, flags=re.IGNORECASE)
    payload = tail[1].strip(" ,:.") if len(tail) > 1 else ""
    payload = re.sub(r"^(que|de)\s+", "", payload, flags=re.IGNORECASE).strip()
    return (float(seconds), payload)


# ---------- instancia compartida + API de voz ----------

_INSTANCE: Reminders | None = None


def get() -> Reminders | None:
    global _INSTANCE
    if _INSTANCE is None:
        try:
            _INSTANCE = Reminders()
        except Exception:  # noqa: BLE001
            log.exception("No pude abrir los recordatorios")
            return None
    return _INSTANCE


def reset() -> None:
    global _INSTANCE
    _INSTANCE = None


def schedule_from_voice(text: str) -> str:
    """Crea un recordatorio desde una frase de voz. Devuelve la confirmación."""
    parsed = parse_delay(text)
    if parsed is None:
        return "¿En cuánto tiempo te lo recuerdo, Mr. C?"
    seconds, payload = parsed
    if not payload:
        payload = "lo que me pediste"
    rem = get()
    if rem is None:
        return "Mis recordatorios están desconectados, Mr. C."
    try:
        rem.add(payload, datetime.now() + timedelta(seconds=seconds))
    except Exception:  # noqa: BLE001
        log.exception("Error guardando un recordatorio")
        return "No pude programarlo, Mr. C."
    mins = round(seconds / 60) if seconds >= 60 else 0
    cuando = f"en {mins} minuto{'s' if mins != 1 else ''}" if mins else "en unos segundos"
    return f"Listo, te recuerdo {cuando}: {payload}."


def due_messages() -> list[str]:
    """Mensajes ya hablables de los recordatorios vencidos."""
    rem = get()
    if rem is None:
        return []
    try:
        return [f"Recordatorio, Mr. C: {t}." for t in rem.due_now()]
    except Exception:  # noqa: BLE001
        log.exception("Error consultando recordatorios vencidos")
        return []
