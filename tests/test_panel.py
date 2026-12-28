import json
from datetime import date

import pytest
from durable_agent import Engine, Journal
from fastapi.testclient import TestClient

from neo import config
from neo.jobs import Jobs
from neo.panel.app import create_app
from neo.store import Store
from neo.study.calendar import ics

CLASS = """WEBVTT

00:00:05.000 --> 00:00:09.000
Tienen que entregar el informe de redes el viernes.

00:00:12.000 --> 00:00:16.000
El parcial es el 14 de enero.

00:00:20.000 --> 00:00:24.000
Hay que leer el capítulo tres.
"""


@pytest.fixture
def parts(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "RECORDINGS_DIR", str(tmp_path / "rec"))
    monkeypatch.setattr(config, "AUDIO_DIR", str(tmp_path / "audio"))
    monkeypatch.setattr(config, "LIBRARY_DB", str(tmp_path / "library.db"))
    monkeypatch.setenv("STUDY_TUTOR_DATA", str(tmp_path / "study"))
    store = Store(tmp_path / "neo.db")
    jobs = Jobs(store, journal=Journal(tmp_path / "jobs.db"))
    client = TestClient(create_app(store, jobs), base_url="http://127.0.0.1:8020", headers={"x-neo": "1"})
    return store, jobs, client


def turn(store, **fields):
    return store.add_turn({"text": "sube el volumen", "route": "rules"} | fields, {"stt": 200, "first_audio": 400})


def test_the_numbers_match_the_database(parts):
    store, _, client = parts
    ids = [turn(store, text=f"orden {i} distinta {'x' * i}") for i in range(10)]
    turn(store, text="algo que no tiene nada que ver", outcome="error", reason="herramienta")
    for n in ids[:3]:
        client.post(f"/api/turns/{n}/review", json={"good": True})
    client.post(f"/api/turns/{ids[3]}/review", json={"good": False, "reason": "transcripcion"})
    s = client.get("/api/summary").json()

    def count(where):
        return store.rows(f"SELECT COUNT(*) AS n FROM turns WHERE {where}")[0]["n"]

    assert s["turns"] == count("1") == 11
    assert (s["good"], s["reviewed"]) == (count("review = 1"), count("review IS NOT NULL")) == (3, 4)
    assert s["days"][0] | {"day": ""} == {"day": "", "good": 3, "bad": 2, "unseen": 6}
    assert s["reasons"] == {"transcripcion": 1, "herramienta": 1}
    assert s["latency"]["all"]["first_audio"] == {"n": 11, "p50": 400, "p90": 400}


def test_repeating_an_order_marks_the_first_as_suspect(parts):
    store, _, _ = parts
    first = turn(store)
    turn(store)
    assert [t["suspect"] for t in store.turns() if t["id"] == first] == [1]


@pytest.mark.parametrize("headers", [{"host": "evil.example"}, {"sec-fetch-site": "cross-site"}, {"x-neo": ""}])
def test_other_pages_cannot_write(parts, headers):
    store, _, client = parts
    r = client.post("/api/deadlines", json={"title": "x", "due": "2027-01-01"}, headers=headers)
    assert r.status_code == 403 and store.deadlines() == []


def test_other_pages_cannot_read(parts):
    assert parts[2].get("/api/turns", headers={"host": "evil.example"}).status_code == 403


def test_bad_requests_say_why(parts):
    _, _, client = parts
    assert client.post("/api/turns/99/review", json={"good": True}).status_code == 404
    assert client.post("/api/turns/1/review", json={"good": False, "reason": "zzz"}).status_code == 400
    assert client.post("/api/library", json={"path": "/no/existe"}).json()["detail"] == "esa carpeta no existe"
    assert client.put("/api/classes/a.exe?course=R&day=2026-12-23", content=b"x").status_code == 400
    assert client.patch("/api/deadlines/9", json={"status": "done"}).status_code == 404


def upload(client, name="clase.vtt"):
    return client.put(f"/api/classes/{name}?course=Redes&day=2026-12-23", content=CLASS.encode())


def test_a_class_becomes_deadlines_only_after_a_yes(parts):
    store, jobs, client = parts
    assert upload(client, "..%5C..%5Cclase.vtt").status_code == 200
    jobs.work()
    waiting = client.get("/api/deadlines").json()
    assert [(d["due"], d["kind"]) for d in waiting["proposed"]] == [("2026-12-25", "entrega"), ("2027-01-14", "examen")]
    assert waiting["confirmed"] == [] and "VEVENT" not in client.get("/calendar.ics").text
    client.patch(f"/api/deadlines/{waiting['proposed'][0]['id']}", json={"status": "confirmed"})
    assert client.get("/calendar.ics").text.count("BEGIN:VEVENT") == 1
    job = client.get("/api/jobs").json()[0]
    assert job["status"] == "done" and "capítulo tres" in job["result"]["undated"][0]


class Killed(BaseException):
    """Como si se fuera la luz: nada puede atraparlo."""


def test_dying_at_any_point_loses_and_repeats_nothing(tmp_path, monkeypatch):
    path = tmp_path / "clase.vtt"
    path.write_text(CLASS, "utf-8")
    points = 0
    for die_at in range(200):
        folder = tmp_path / str(die_at)
        folder.mkdir()
        store, clock, seen = Store(folder / "neo.db"), [0.0], [0]

        def fault(_point, seen=seen, die_at=die_at):
            seen[0] += 1
            if seen[0] == die_at + 1:
                raise Killed

        def worker(fault=lambda _p: None, folder=folder, store=store, clock=clock):
            journal = Journal(folder / "jobs.db", now=lambda: clock[0])
            return Jobs(store, journal=journal, engine=Engine(journal, fault=fault))

        first = worker(fault)
        run = first.add_class(path, "Redes", date(2026, 12, 23))
        try:
            first.work()
        except Killed:
            points += 1
        clock[0] += 3600  # el dueño anterior ya no da señales
        second = worker()
        second.work()
        assert json.loads(second.journal.get(run)["output"])["proposed"] == 2
        assert len(store.deadlines(status=("proposed",))) == 2, die_at
        if seen[0] <= die_at:
            break
    assert points >= 12


def test_calendar_format():
    row = {"key": "abc", "due": "2027-01-14", "course": "Ética",
           "title": "Ensayo; con ñ, comas y " + "texto largo " * 8, "source": "clase.vtt, minuto 0:12"}
    text = ics([row])
    assert all(len(line.encode()) <= 75 for line in text.split("\r\n"))
    joined = text.replace("\r\n ", "")
    assert "UID:abc@neo" in joined and r"SUMMARY:Ética: Ensayo\; con ñ\, comas" in joined
    assert "DTEND;VALUE=DATE:20270115" in joined


def test_the_day_routines_and_memory(parts, tmp_path, monkeypatch):
    from neo.memory import facts

    monkeypatch.setattr(config, "MEMORY_DB", str(tmp_path / "memory.db"))
    monkeypatch.setattr(facts, "_INSTANCE", None)
    store, _, client = parts
    assert client.post("/api/notes", json={"text": "comprar pilas"}).status_code == 200
    assert client.post("/api/focus", json={"minutes": 0}).status_code == 400
    assert client.post("/api/focus", json={"minutes": 25, "what": "Redes"}).status_code == 200
    today = client.get("/api/today").json()
    assert today["notes"][0]["text"] == "comprar pilas" and today["focus"]["what"] == "Redes"
    assert client.delete("/api/focus").json() == {"minutes": 0}
    assert client.delete("/api/notes/1").status_code == 200 and client.delete("/api/notes/9").status_code == 404

    bad = client.post("/api/routines", json={"name": "Noche", "steps": ["apaga la pc"]})
    assert bad.status_code == 400 and "delicado" in bad.json()["detail"]
    good = {"name": "Año nuevo", "steps": ["volumen al 80"], "at": "23:59"}
    assert client.post("/api/routines", json=good).status_code == 200
    assert client.get("/api/routines").json()[0]["when"] == "todos los días a las 23:59"
    assert client.delete("/api/routines/Año nuevo").status_code == 200

    for kind, name, text in (("facts", "", "Me gusta el jazz"), ("snippets", "firma", "Christian"),
                             ("words", "versel", "Vercel")):
        assert client.post(f"/api/memory/{kind}", json={"name": name, "text": text}).status_code == 200
        assert len(client.get("/api/memory").json()[kind]) == 1
        assert client.delete(f"/api/memory/{kind}/1").status_code == 200
        assert client.get("/api/memory").json()[kind] == []
    assert client.delete("/api/memory/turns/1").status_code == 404
    assert client.post("/api/notes", json={"text": "x"}, headers={"x-neo": "0"}).status_code == 403


def test_measuring_from_the_panel(parts, tmp_path, monkeypatch):
    _, _, client = parts
    from neo.panel import app, measuring

    folder = tmp_path / "results"
    fake = "import json,sys,pathlib;p=pathlib.Path(sys.argv[1]);" \
           "p.joinpath('progress.json').write_text(json.dumps({'done':60,'of':60}));" \
           "p.joinpath('2026-01-01-x.json').write_text(json.dumps({'machine':{'voice':'piper'},'summary':{'right':50},'results':[]}))"
    real = measuring.subprocess.Popen
    command = [measuring.sys.executable, "-c", fake, str(folder)]
    monkeypatch.setattr(measuring.subprocess, "Popen", lambda _c, **_k: real(command))
    monkeypatch.setattr(app, "Measuring", lambda: measuring.Measuring(folder))
    client = TestClient(create_app(*parts[:2]), base_url="http://127.0.0.1:8020", headers={"x-neo": "1"})
    assert client.get("/api/measure").json()["last"] is None
    assert client.post("/api/measure").json()["running"]
    assert client.post("/api/measure").status_code == 400  # una a la vez
    while (state := client.get("/api/measure").json())["running"]:
        pass
    assert (state["done"], state["error"], state["last"]["summary"]) == (60, "", {"right": 50})
