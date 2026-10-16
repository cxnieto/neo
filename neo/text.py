"""Utilidades de texto compartidas (español hablado)."""
from __future__ import annotations

import unicodedata
from collections.abc import Iterable


def normalize(text: str | None) -> str:
    """Minúsculas, sin acentos y con espacios colapsados: ``"¿Qué  Hora?"`` -> ``"¿que hora?"``."""
    text = unicodedata.normalize("NFKD", (text or "").lower())
    text = text.encode("ascii", "ignore").decode("ascii")
    return " ".join(text.split())


def join_es(items: Iterable[object]) -> str:
    """Enumera en español: ``["a", "b", "c"]`` -> ``"a, b y c"``."""
    parts = [str(i) for i in items if i]
    if len(parts) <= 1:
        return "".join(parts)
    return ", ".join(parts[:-1]) + " y " + parts[-1]
