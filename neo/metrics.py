"""Latencia por turno: cuánto tarda NEO en empezar a responder.

Cada turno deja una línea en ``neo.log`` y otra en ``latency.csv``. Para resumir:
``python -m neo.metrics`` → mediana y p90 de cada fase.
"""
from __future__ import annotations

import csv
import logging
import statistics
import sys
import time
from datetime import datetime
from pathlib import Path

from neo import config

log = logging.getLogger("neo.metrics")

FIELDS = ("stt_ms", "llm_first_ms", "first_audio_ms", "total_ms")


class TurnTimer:
    """Cronómetro de un turno. ``t0`` = fin de la voz de Mr. C (llega el audio)."""

    def __init__(self) -> None:
        self.t0 = time.perf_counter()
        self.route = ""
        self._marks: dict[str, float] = {}

    def mark(self, name: str, at: float | None = None) -> None:
        """Registra la primera vez que ocurre ``name`` (las siguientes se ignoran)."""
        self._marks.setdefault(name, at if at is not None else time.perf_counter())

    def ms(self, name: str) -> int | None:
        at = self._marks.get(name)
        return None if at is None else round((at - self.t0) * 1000)

    def finish(self) -> dict[str, int | None]:
        self.mark("total")
        row = {
            "stt_ms": self.ms("stt"),
            "llm_first_ms": self.ms("llm_first"),
            "first_audio_ms": self.ms("first_audio"),
            "total_ms": self.ms("total"),
        }
        log.info("turn route=%s %s", self.route or "-",
                 " ".join(f"{k}={v}" for k, v in row.items() if v is not None))
        if config.METRICS_ENABLED:
            _append_csv(Path(config.METRICS_FILE), self.route, row)
        return row


def _append_csv(path: Path, route: str, row: dict[str, int | None]) -> None:
    try:
        new = not path.exists()
        with path.open("a", newline="", encoding="utf-8") as fh:
            writer = csv.writer(fh)
            if new:
                writer.writerow(("ts", "route", *FIELDS))
            writer.writerow((datetime.now().isoformat(timespec="seconds"), route,
                             *("" if row[k] is None else row[k] for k in FIELDS)))
    except OSError:
        log.warning("No pude escribir %s", path, exc_info=True)


def summarize(path: Path) -> str:
    """Mediana y p90 por columna y ruta, en texto plano."""
    with path.open(encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    if not rows:
        return "Sin datos todavía."
    lines = [f"{len(rows)} turnos en {path}"]
    for route in sorted({r["route"] for r in rows}):
        sub = [r for r in rows if r["route"] == route]
        parts = []
        for field in FIELDS:
            vals = sorted(int(r[field]) for r in sub if r.get(field))
            if vals:
                p90 = vals[min(len(vals) - 1, round(0.9 * (len(vals) - 1)))]
                parts.append(f"{field} p50={statistics.median(vals):.0f} p90={p90}")
        lines.append(f"  {route or '-'} ({len(sub)}): " + " · ".join(parts))
    return "\n".join(lines)


if __name__ == "__main__":
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(config.METRICS_FILE)
    print(summarize(target) if target.exists() else f"No existe {target}")
