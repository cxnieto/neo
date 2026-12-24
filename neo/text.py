"""Utilidades de texto compartidas (español hablado)."""
from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable


def normalize(text: str | None) -> str:
    """Minúsculas, sin acentos y con espacios colapsados: ``"¿Qué  Hora?"`` -> ``"¿que hora?"``."""
    text = unicodedata.normalize("NFKD", (text or "").lower())
    text = text.encode("ascii", "ignore").decode("ascii")
    return " ".join(text.split())


_COURTESY = r"por ?favor|porfa(?:vor)?|gracias|si puedes|oye|a ver|bueno"
_COURTESY_START = re.compile(rf"^[\s¿¡]*(?:{_COURTESY})[\s,.]+", re.IGNORECASE)
_COURTESY_END = re.compile(rf"[\s,.]+(?:{_COURTESY})(?=[\s.!?]*$)", re.IGNORECASE)


def strip_courtesy(text: str, end: bool = True) -> str:
    """Quita la cortesía de los extremos: "sube el volumen, por favor" -> "sube el volumen"."""
    before = None
    while text != before:
        before = text
        text = _COURTESY_START.sub("", text)
        text = _COURTESY_END.sub("", text) if end else text
    return text.strip()


_UNITS = {w: i for i, w in enumerate(
    "cero uno dos tres cuatro cinco seis siete ocho nueve diez once doce trece catorce quince dieciseis diecisiete "
    "dieciocho diecinueve veinte veintiuno veintidos veintitres veinticuatro veinticinco veintiseis veintisiete "
    "veintiocho veintinueve".split())}
_TENS = {w: 30 + 10 * i for i, w in enumerate("treinta cuarenta cincuenta sesenta setenta ochenta noventa".split())}
_NUMBER = re.compile(rf"\b(?:({'|'.join(_TENS)})(?: y (uno|dos|tres|cuatro|cinco|seis|siete|ocho|nueve))?|"
                     rf"({'|'.join(_UNITS)})|(cien))\b")


def digits(text: str) -> str:
    """Números en palabras, de 0 a 100, a cifras: "treinta y cinco" -> "35". Espera texto normalizado."""
    def value(m: re.Match) -> str:
        if m[1]:
            return str(_TENS[m[1]] + _UNITS.get(m[2] or "", 0))
        return "100" if m[4] else str(_UNITS[m[3]])
    return _NUMBER.sub(value, text)


def join_es(items: Iterable[object]) -> str:
    """Enumera en español: ``["a", "b", "c"]`` -> ``"a, b y c"``."""
    parts = [str(i) for i in items if i]
    if len(parts) <= 1:
        return "".join(parts)
    return ", ".join(parts[:-1]) + " y " + parts[-1]


# Abreviaturas cuyo punto no cierra frase ("Mr. C" no debe partirse en "Mr." + "C").
_ABBREVIATIONS = {"mr", "mrs", "ms", "sr", "sra", "srta", "dr", "dra", "ud", "uds",
                  "lic", "ing", "prof", "etc", "ej", "vs", "aprox", "pag", "num"}
_SENTENCE_END = ".?!…"


class SentenceSplitter:
    """Corta texto que llega a trozos (streaming del LLM) en frases completas.

    Una frase termina en ``. ? ! …`` seguido de espacio, o en salto de línea. Las
    frases de menos de ``min_chars`` se juntan con la siguiente para que la voz no
    suene entrecortada.
    """

    def __init__(self, min_chars: int = 20) -> None:
        self.min_chars = min_chars
        self._buf = ""

    def feed(self, delta: str) -> list[str]:
        self._buf += delta
        out: list[str] = []
        start = 0
        i = 0
        while i < len(self._buf):
            ch = self._buf[i]
            nxt = self._buf[i + 1] if i + 1 < len(self._buf) else ""
            cut = ch == "\n" or (ch in _SENTENCE_END and nxt.isspace() and not self._is_abbrev(i))
            if cut:
                candidate = self._buf[start:i + 1].strip()
                if candidate and (len(candidate) >= self.min_chars or ch == "\n"):
                    out.append(candidate)
                    start = i + 1
                elif not candidate:
                    start = i + 1
            i += 1
        self._buf = self._buf[start:]
        return out

    def flush(self) -> str:
        rest, self._buf = self._buf.strip(), ""
        return rest

    def _is_abbrev(self, dot: int) -> bool:
        if self._buf[dot] != ".":
            return False
        j = dot
        while j > 0 and self._buf[j - 1].isalpha():
            j -= 1
        return self._buf[j:dot].lower() in _ABBREVIATIONS


def split_sentences(text: str, min_chars: int = 20) -> list[str]:
    """Versión no incremental de :class:`SentenceSplitter`."""
    splitter = SentenceSplitter(min_chars)
    parts = splitter.feed(text)
    rest = splitter.flush()
    return parts + [rest] if rest else parts
