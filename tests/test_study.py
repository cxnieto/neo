import hashlib
import sqlite3
from datetime import date, timedelta

import numpy as np
import pytest
from cited_rag.index import tokens
from study_tutor.extract import Page

from neo.store import Store
from neo.study import agenda, library

TODAY = date(2026, 12, 23)  # miércoles


@pytest.fixture
def store(monkeypatch, tmp_path):
    monkeypatch.setenv("STUDY_TUTOR_DATA", str(tmp_path / "study"))
    return Store(":memory:")


def ask(store, text):
    command = agenda.parse(text, store, TODAY)
    return command and command.run()


def test_note_and_ask(store):
    assert ask(store, "anota que el parcial de Bases de Datos es el viernes") == (
        "Anotado: Parcial de Bases de Datos, pasado mañana.")
    assert ask(store, "¿cuándo es el parcial de bases de datos?") == "Parcial de Bases de Datos: pasado mañana."
    assert "Parcial de Bases de Datos" in ask(store, "¿qué tengo que entregar esta semana?")
    assert ask(store, "¿qué exámenes tengo mañana?") == "No tienes exámenes mañana, Mr. C."
    assert ask(store, "¿cuándo es el parcial de química?").startswith("No tengo fecha")


def test_accents_and_far_dates(store):
    assert ask(store, "agenda la exposición de Ética para el 15 de enero") == (
        "Anotado: Exposición de Ética, el viernes 15 de enero.")
    assert store.deadlines()[0]["due"] == "2027-01-15"


def test_the_same_deadline_twice_is_one(store):
    for _ in range(2):
        ask(store, "anota la entrega de Redes para el lunes")
    assert len(store.deadlines()) == 1


def test_done(store):
    ask(store, "anota la entrega de Redes para el lunes")
    assert ask(store, "ya entregué la tarea de redes") == "Bien. Entrega de Redes, hecho."
    assert store.deadlines() == []


@pytest.mark.parametrize("text", ["recuerda que la tarea me cuesta", "recuérdame en 10 minutos la tarea",
                                  "abre spotify", "qué hora es", "anota esto", "guarda el proyecto"])
def test_other_phrases_are_not_agenda(store, text):
    assert agenda.parse(text, store, TODAY) is None


def test_deciding_writes_nothing(store):
    agenda.parse("anota que el parcial de Redes es el viernes", store, TODAY)
    assert store.deadlines() == []


def test_exams_come_from_study_tutor(store, tmp_path):
    (tmp_path / "study").mkdir()
    with sqlite3.connect(tmp_path / "study" / "study.db") as db:
        db.execute("CREATE TABLE subjects (id INTEGER PRIMARY KEY, name TEXT, exam TEXT)")
        db.execute("INSERT INTO subjects (name, exam) VALUES ('Redes', ?)", ((TODAY + timedelta(1)).isoformat(),))
    assert ask(store, "¿qué exámenes tengo esta semana?") == "Solo tienes Examen de Redes, mañana."


class Words:
    """Embeddings por palabras: mismas palabras, misma dirección. Sin descargar modelos."""

    name = "words"

    def passages(self, texts):
        return np.stack([self.query(t) for t in texts])

    def query(self, text):
        v = np.zeros(512, np.float32)
        for t in tokens(text):
            v[int(hashlib.md5(t.encode()).hexdigest(), 16) % 512] += 1
        return v / (np.linalg.norm(v) or 1)


@pytest.fixture
def lib(tmp_path, monkeypatch):
    monkeypatch.setattr("cited_rag.answer.MIN_RELEVANCE", 0.1)
    monkeypatch.setattr("cited_rag.answer.check.__defaults__", (0.5,))
    lib = library.Library(Words(), tmp_path / "library.db")
    pages = [Page(3, ("Primera forma normal", "La primera forma normal exige valores atómicos.")),
             Page(4, ("Segunda forma normal", "La segunda forma normal elimina dependencias parciales."))]
    lib.index.put("BD/normalizacion.pdf", "v1", library.pages_to_chunks("BD/normalizacion.pdf", pages, "BD"))
    return lib


def says(lib, *deltas):
    found = library.Found()
    return list(lib.answer("primera forma normal", lambda _m: iter(deltas), found)), found


def test_answer_brings_its_page(lib):
    said, found = says(lib, "La primera forma normal exige", " valores atómicos", " [1].")
    assert said == ["La primera forma normal exige valores atómicos.", "Está en normalizacion, página 3."]
    assert found.sources == [{"name": "BD/normalizacion.pdf", "page": 3}]


def test_a_sentence_is_said_as_soon_as_its_citation_closes(lib):
    pulled = []

    def llm(_messages):
        for delta in ("La primera forma normal exige valores atómicos. [1] ", "Otra ", "cosa."):
            pulled.append(delta)
            yield delta

    stream = lib.answer("primera forma normal", llm, library.Found())
    assert next(stream) == "La primera forma normal exige valores atómicos."
    assert len(pulled) <= 2


def test_what_is_not_supported_is_not_said(lib):
    said, found = says(lib, "Fue inventada por Edgar Codd en 1970 [1].")
    assert "Codd" not in " ".join(said) and "página 3" in said[-1]
    assert found.status == "unsupported" and found.dropped


def test_not_in_the_files(lib):
    said, found = says(lib, "NOT_", "FOUND")
    assert found.status == "not_found" and "No encontré" in said[0]


def test_a_chunk_never_crosses_pages():
    pages = [Page(n, tuple(f"línea {i} " + "x" * 80 for i in range(30))) for n in (1, 2)]
    chunks = library.pages_to_chunks("a.pdf", pages)
    assert {c.start for c in chunks} == {1, 2} and all(c.start == c.end for c in chunks)
    assert sum(c.text.count("línea") for c in chunks) == 60


@pytest.mark.parametrize(("text", "asked"), [
    ("¿Qué dice el PDF sobre normalización?", "normalización"),
    ("busca en mis apuntes la segunda forma normal", "la segunda forma normal"),
    ("según el material, qué es una clave foránea", "qué es una clave foránea"),
    ("abre el documento", None), ("qué hora es", None)])
def test_which_questions_are_about_files(text, asked):
    assert library.question(text) == asked
