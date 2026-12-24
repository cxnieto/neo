"""Cronómetro de un turno de voz, desde que Mr. C deja de hablar.

``python -m neo.metrics`` resume ``neo.db``: mediana y p90 de cada etapa.
"""
from __future__ import annotations

import logging
import time
from typing import Any

log = logging.getLogger("neo.metrics")


class TurnTimer:
    """``t0`` es el final de la voz, no el momento en que llega el audio: la espera de
    silencio también es latencia y Mr. C la sufre."""

    def __init__(self, ended_at: float | None = None) -> None:
        self.t0 = time.perf_counter() if ended_at is None else ended_at
        self.route = ""
        self.turn: dict[str, Any] = {}
        self._marks: dict[str, float] = {}

    def mark(self, name: str, at: float | None = None) -> None:
        """Registra la primera vez que ocurre ``name`` (las siguientes se ignoran)."""
        self._marks.setdefault(name, at if at is not None else time.perf_counter())

    def note(self, **fields: Any) -> None:
        self.turn.update(fields)

    def ms(self, name: str) -> int | None:
        at = self._marks.get(name)
        return None if at is None else round((at - self.t0) * 1000)

    def finish(self) -> dict[str, int]:
        self.mark("total")
        spans = {name: self.ms(name) for name in self._marks}
        log.info("turn route=%s %s", self.route or "-", " ".join(f"{k}={v}" for k, v in spans.items()))
        return spans


if __name__ == "__main__":
    from neo.store import Store, report

    print(report(Store()))
