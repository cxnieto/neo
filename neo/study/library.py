"""Preguntas sobre los archivos de Mr. C con la página de donde sale cada frase.

study-tutor lee los archivos, cited-rag los busca y comprueba cada frase contra la página que
cita. Lo que no se sostiene no se dice. Nada de esto sale de la PC.
"""
from __future__ import annotations

import hashlib
import logging
import re
import threading
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from neo import config
from neo.text import normalize, strip_courtesy

log = logging.getLogger("neo.library")

MAX_CHARS = 900
_ABOUT = r"(?:pdfs?|documentos?|material(?:es)?|apuntes|libros?|diapositivas|notas de clase|archivos? de clase)"
_ASK = re.compile(rf"\b(?:que dicen?|busca|segun|explica\w*|resume\w*|donde|encuentra)\b.*\b(?:mis?|los?|las?|el|la)"
                  rf" {_ABOUT}\b")
_LEAD = re.compile(rf"^.*?\b{_ABOUT}\b(?:\s+(?:sobre|acerca de|de|del)\b)?\s*,?\s*", re.IGNORECASE)
_MARK = re.compile(r"\s*\[\d+\]")


def question(text: str) -> str | None:
    """"¿Qué dice el PDF sobre normalización?" -> "normalización". None si no pregunta por sus archivos."""
    raw = strip_courtesy(text)
    if not _ASK.search(normalize(raw).strip("?¿!¡ ")):
        return None
    return _LEAD.sub("", raw).strip(" ?¿.") or raw


@dataclass
class Found:
    """Se llena mientras se habla: qué se dijo, de dónde salió y qué se descartó."""

    status: str = "answered"
    sentences: list[str] = field(default_factory=list)
    sources: list[dict[str, Any]] = field(default_factory=list)
    dropped: list[str] = field(default_factory=list)


def pages_to_chunks(name: str, pages: Iterable[Any], about: str = "") -> list[Any]:
    """Trozos de hasta MAX_CHARS sin cruzar páginas: así la cita siempre es una página exacta."""
    from cited_rag.chunk import Chunk

    chunks = []
    for page in pages:
        title = page.lines[0][:80] if page.lines else ""
        block: list[str] = []
        for line in [*page.lines, None]:
            if block and (line is None or sum(map(len, block)) + len(line) > MAX_CHARS):
                chunks.append(Chunk(name, title, page.number, page.number, "\n".join(block), about))
                block = []
            if line is not None:
                block.append(line)
    return chunks


class Library:
    def __init__(self, embedder: Any = None, database: str | Path | None = None) -> None:
        from cited_rag.index import Index

        if embedder is None:
            from cited_rag.embed import E5

            embedder = E5()
        self.path = Path(database or config.LIBRARY_DB)
        self.index = Index(self.path, embedder)
        self._lock = threading.RLock()
        self._version = self._data_version()

    def _data_version(self) -> int:
        return self.index.db.execute("PRAGMA data_version").fetchone()[0]

    def _refresh(self) -> None:
        """El proceso de fondo indexa y el de voz pregunta: aquí se entera de lo nuevo."""
        if (now := self._data_version()) != self._version:
            self.index.reload()
            self._version = now

    def add(self, path: Path, course: str = "") -> bool:
        """Lee e indexa un archivo. False si ya estaba igual."""
        from study_tutor.extract import read

        sha = hashlib.sha256(path.read_bytes()).hexdigest()
        name = f"{course}/{path.name}" if course else path.name
        with self._lock:
            return self.index.put(name, sha, pages_to_chunks(name, read(path), course))

    def documents(self) -> list[dict[str, Any]]:
        with self._lock:
            self._refresh()
            rows = self.index.db.execute("SELECT f.path, COUNT(c.path), MAX(c.end) FROM files f "
                                         "LEFT JOIN chunks c ON c.path = f.path GROUP BY f.path ORDER BY f.path")
            return [{"name": name, "chunks": chunks, "pages": pages or 0} for name, chunks, pages in rows]

    def remove(self, name: str) -> bool:
        with self._lock:
            return self.index.remove(name)

    def answer(self, asked: str, llm: Callable[[list[dict]], Iterator[str]], found: Found) -> Iterator[str]:
        """Frases listas para decir. Cada una se comprueba antes de salir, no al final."""
        from cited_rag.answer import MIN_RELEVANCE, NOT_FOUND, build_messages, check, parse

        with self._lock:
            self._refresh()
            hits = self.index.search(asked)
        if not hits or max(h.similarity for h in hits) < MIN_RELEVANCE:
            found.status = "not_found"
            yield "Eso no está en tus archivos, Mr. C."
            return
        splitter = CitedSentences()
        text = ""

        def ready(pieces: list[str]) -> Iterator[str]:
            for sentence in parse(" ".join(pieces)):
                problem = check(sentence, hits, self.index)
                if problem:
                    log.info("Frase descartada (%s)", problem)
                    found.dropped.append(f"{sentence.text} — {problem}")
                    continue
                for n in sentence.citations:
                    source = {"name": hits[n - 1].chunk.path, "page": hits[n - 1].chunk.start}
                    if source not in found.sources:
                        found.sources.append(source)
                said = _MARK.sub("", sentence.text)
                found.sentences.append(said)
                yield said

        for delta in llm(build_messages(asked, hits)):
            text += delta
            if NOT_FOUND in text:
                break
            yield from ready(splitter.feed(delta))
        if NOT_FOUND not in text:
            yield from ready([rest] if (rest := splitter.flush()) else [])
        if not found.sentences:
            found.status = "not_found" if NOT_FOUND in text else "unsupported"
            best = hits[0].chunk
            found.sources = [{"name": best.path, "page": best.start}]
            yield (f"No encontré una respuesta segura, Mr. C. Lo más cercano está en "
                   f"{spoken_name(best.path)}, página {best.start}.")
            return
        first = found.sources[0]
        yield f"Está en {spoken_name(first['name'])}, página {first['page']}."


class CitedSentences:
    """Corta el texto del modelo en frases con su cita dentro: "Así es [2]." y "Así es. [2]"."""

    _END = re.compile(r"[.!?…](?:\s*\[\d+\])*\s+(?=[^\s\[])|\n+")

    def __init__(self) -> None:
        self._buffer = ""

    def feed(self, delta: str) -> list[str]:
        self._buffer += delta
        cuts = [m.end() for m in self._END.finditer(self._buffer)
                if "[" in self._buffer[:m.end()] or len(self._buffer) > 200]
        if not cuts:
            return []
        whole, self._buffer = self._buffer[:cuts[-1]], self._buffer[cuts[-1]:]
        return [whole]

    def flush(self) -> str:
        rest, self._buffer = self._buffer.strip(), ""
        return rest


def spoken_name(path: str) -> str:
    return re.sub(r"[_-]+", " ", Path(path).stem)
