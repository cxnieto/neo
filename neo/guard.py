"""toolgate delante de lo que propone el modelo.

Lo que Mr. C ordena con sus palabras no pasa por aquí: el riesgo es que un documento leído
convenza al modelo de sacar datos. Por eso el historial se vuelve a clasificar en cada
revisión: si una respuesta salió de un archivo, una búsqueda web posterior pide permiso, y
deja de pedirlo cuando esa respuesta sale del historial.
"""
from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path
from typing import Any

from toolgate import Gate, Policy

ALLOW, ASK, DENY = "allow", "ask", "deny"
_ORDER = {ALLOW: 0, ASK: 1, DENY: 2}


class Guard:
    def __init__(self, path: Path | None = None) -> None:
        self.policy = Policy.load(path or Path(__file__).with_name("policy.toml"))

    def check(self, request: str, steps: Iterable[tuple[str, dict[str, Any]]],
              history: Iterable[dict[str, str]] = (), documents: Iterable[str] = ()) -> tuple[str, str]:
        """Lo más estricto que se decida para todo el plan, con su motivo."""
        gate, private = Gate(self.policy), set(documents)
        for turn in history:
            if turn["role"] == "user":
                gate.user_said(turn["content"])
            elif turn["content"] in private:
                gate.saw("read_document", turn["content"])
        gate.user_said(request)
        worst, why = ALLOW, ""
        for name, args in steps:
            found = gate.check(name, args)
            if _ORDER[found.action] > _ORDER[worst]:
                worst, why = found.action, found.reason
        return worst, why
