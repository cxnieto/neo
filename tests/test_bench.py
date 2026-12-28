"""El banco de pruebas y la preparación, sin modelos ni descargas reales."""
import hashlib
import json
import tempfile
import unittest
import wave
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np

from neo import bench, config, setup
from tests.test_assistant import AssistantTestCase, FakeBrain


class Loud:
    """VAD de mentira: habla donde hay sonido."""

    def is_speech(self, frame, _rate):
        return np.abs(np.frombuffer(frame, np.int16)).max() > 0


def recording(path: Path, *pieces: tuple[int, int]) -> None:
    """(ms, volumen) por tramo."""
    pcm = np.concatenate([np.full(ms * 16, level, np.int16) for ms, level in pieces])
    with wave.open(str(path), "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(config.SAMPLE_RATE)
        f.writeframes(pcm.tobytes())


class TestMeasure(AssistantTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.a.brain = FakeBrain(stream=["Claro."])
        self.a.listener.vad = Loud()

    def measure(self, tmp: Path, rows, heard):
        self.a.transcriber.transcribe = lambda _audio, texts=iter(heard): next(texts)
        with patch.object(bench.time, "sleep"):
            return bench.measure(self.a, tmp, rows, realtime=False)

    def test_mide_la_orden_y_la_compara(self) -> None:
        tmp = Path(tempfile.mkdtemp())
        recording(tmp / "01.wav", (300, 0), (900, 900))
        recording(tmp / "02.wav", (300, 0), (900, 900))
        rows = [{"text": "¿qué hora es?", "intent": "time"}, {"text": "sube el volumen", "intent": "volume_up"},
                {"text": "sin grabar", "intent": "other"}]
        got = self.measure(tmp, rows, ["Neo, ¿qué hora es?", "nada para neo"])
        self.assertEqual([r["did"] for r in got], ["time", None])
        self.assertEqual((got[0]["word_errors"], got[0]["cut"], got[0]["early"]), (0, False, True))
        self.assertEqual(got[1]["outcome"], "missed")
        total = bench.summary(got)
        self.assertEqual((total["phrases"], total["right"], total["missed"]), (2, 1, 1))
        report = bench.markdown({"machine": bench.machine(), "summary": total, "results": got})
        self.assertIn("| Right action | 1 |", report)


def test_errores_de_palabras():
    assert bench.word_errors("¿Qué hora es?", "que hora es") == (0, 3)
    assert bench.word_errors("sube el volumen", "sube volumen ya") == (2, 3)
    assert bench.word_errors("hola neo", "") == (2, 2)


def test_las_frases_tienen_intencion_conocida():
    from neo.brain import router

    known = {r["intent"] for r in router.phrases()} | {"agenda", "documents"}
    rows = bench.phrases()
    assert len(rows) == 60
    assert {r["intent"] for r in rows} <= known


def test_el_agente_cuenta_por_la_herramienta():
    assert bench.label({"route": "agent", "action": "get_weather", "text": ""}) == "weather"
    assert bench.label({"route": "agent", "action": "", "text": ""}) == "other"


def _serve(data: bytes):
    import io

    reply = io.BytesIO(data)
    reply.headers = {"Content-Length": str(len(data))}
    return patch.object(setup.urllib.request, "urlopen", return_value=reply)


def test_una_descarga_alterada_no_se_usa(tmp_path):
    good = hashlib.sha256(b"bueno").hexdigest()
    with _serve(b"bueno"):
        setup.download("https://x", good, tmp_path / "a", lambda *_: None, "a")
    assert (tmp_path / "a").read_bytes() == b"bueno"
    with _serve(b"malo"):
        try:
            setup.download("https://x", good, tmp_path / "b", lambda *_: None, "b")
        except RuntimeError as exc:
            assert "distinto" in str(exc)
        else:
            raise AssertionError("aceptó un archivo alterado")
    assert [p.name for p in tmp_path.iterdir()] == ["a"]


def test_un_paso_que_falla_no_impide_los_demas():
    def broken(_progress):
        raise RuntimeError("sin internet")

    lines: list[str] = []
    with patch.object(setup, "STEPS", (("Voz", broken), ("Oído", lambda _p: "Oído listo"))):
        assert setup.run(lambda *_: None, lines.append) == 1
    assert "sin internet" in lines[0] and lines[1] == "[OK]  Oído listo"


def test_descarga_el_modelo_que_falta():
    part = SimpleNamespace(total=10 << 20, completed=5 << 20, status="pulling")
    client = SimpleNamespace(list=lambda: SimpleNamespace(models=[]), pull=lambda _m, stream: iter([part]))
    seen: list[float] = []
    with patch("neo.brain.llm.connect_ollama", return_value=client):
        assert config.OLLAMA_MODEL in setup.llm(lambda _t, share: seen.append(share))
    assert seen[-1] == 0.5


def test_el_informe_se_guarda_como_json():
    json.dumps(bench.machine())


class TestAuto(unittest.TestCase):
    def test_hace_las_voces_y_cuenta_como_le_fue(self) -> None:
        made: list[str] = []

        class Piper:
            def __init__(self, *_a):
                pass

            def synth(self, text):
                made.append(text)
                return np.full(22050, 900, np.int16), 22050

            def close(self):
                made.append("close")

        out, data = Path(tempfile.mkdtemp()), Path(tempfile.mkdtemp())
        with patch("neo.audio.tts.PiperProcess", Piper), patch.object(bench, "DATA_DIR", data), \
                patch.object(bench, "run", side_effect=lambda _f, _o, voice, told: told(3) or int(voice != "piper")):
            self.assertEqual(bench.auto(out), 0)
        self.assertEqual((len(made), made[0], made[-1]), (61, "Neo, sube el volumen", "close"))
        pcm = bench.read_wav(data / "bench-piper" / "01.wav")
        self.assertEqual((len(pcm), int(pcm[0]), int(pcm[-1])), (20000, 0, 900))
        self.assertEqual(json.loads((out / "progress.json").read_text())["done"], 60)
        with patch("neo.audio.tts.PiperProcess", side_effect=OSError("no hay voz")), \
                patch.object(bench, "DATA_DIR", Path(tempfile.mkdtemp())):
            self.assertEqual(bench.auto(out), 1)
        self.assertIn("no hay voz", (out / "progress.json").read_text())
