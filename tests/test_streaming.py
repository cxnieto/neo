import os
import stat
import sys
import tempfile
import textwrap
import time
import types
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from neo import config, metrics
from neo.audio import tts
from neo.text import SentenceSplitter, split_sentences
from tests.test_brain import BrainTestCase, FakeCloud, FakeOllama


class TestSentenceSplitter(unittest.TestCase):
    def test_no_parte_en_abreviaturas(self) -> None:
        self.assertEqual(
            split_sentences("Hola, Mr. C. ¿Cómo estás hoy? Todo bien."),
            ["Hola, Mr. C. ¿Cómo estás hoy?", "Todo bien."],
        )

    def test_incremental_token_a_token(self) -> None:
        s = SentenceSplitter(min_chars=10)
        out: list[str] = []
        for tok in "Claro que sí. El clima está bueno hoy. ¿Algo más?".split(" "):
            out += s.feed(" " + tok)
        self.assertEqual(out, ["Claro que sí.", "El clima está bueno hoy."])
        self.assertEqual(s.flush(), "¿Algo más?")

    def test_frases_cortas_se_juntan(self) -> None:
        self.assertEqual(split_sentences("Sí. Claro. Lo hago ahora mismo, Mr. C."),
                         ["Sí. Claro. Lo hago ahora mismo, Mr. C."])

    def test_decimales_no_cortan(self) -> None:
        self.assertEqual(split_sentences("Son 3.5 grados más que ayer en la ciudad."),
                         ["Son 3.5 grados más que ayer en la ciudad."])


class StreamingOllama(FakeOllama):
    """chat(stream=True) devuelve un generador de trozos, como ollama-python."""

    def __init__(self, deltas, tool_calls=None, fail=False):
        super().__init__(fail=fail)
        self.deltas, self.stream_tools = deltas, tool_calls
        self.closed = False

    def chat(self, **kwargs):
        if not kwargs.get("stream"):
            return super().chat(**kwargs)
        self.calls.append({**kwargs, "messages": list(kwargs["messages"])})
        return self._gen()

    def _gen(self):
        try:
            if self.fail:
                raise ConnectionError("ollama caído")
            for d in self.deltas:
                yield {"message": {"role": "assistant", "content": d, "tool_calls": None}}
            if self.stream_tools:
                yield {"message": {"role": "assistant", "content": "", "tool_calls": self.stream_tools}}
        finally:
            self.closed = True


DELTAS = ["Hola, Mr. C. ", "Hoy estoy de ", "maravilla, gracias. ", "¿Y tú qué tal?"]


class TestBrainStreaming(BrainTestCase):
    def setUp(self) -> None:
        super().setUp()
        self._min = config.STREAM_MIN_CHARS
        config.STREAM_MIN_CHARS = 20

    def tearDown(self) -> None:
        config.STREAM_MIN_CHARS = self._min
        super().tearDown()

    def test_ask_stream_da_frases_y_guarda_el_turno(self) -> None:
        fake = StreamingOllama(DELTAS)
        brain = self.make(fake)
        out = list(brain.ask_stream("¿cómo estás?"))
        self.assertEqual(out, ["Hola, Mr. C. Hoy estoy de maravilla, gracias.", "¿Y tú qué tal?"])
        self.assertEqual(brain.turns[-1]["content"], "".join(DELTAS).strip())
        self.assertEqual(fake.calls[-1]["keep_alive"], -1.0)
        self.assertTrue(fake.closed)

    def test_cortar_el_stream_guarda_lo_dicho(self) -> None:
        fake = StreamingOllama(DELTAS)
        brain = self.make(fake)
        gen = brain.ask_stream("¿cómo estás?")
        next(gen)
        gen.close()
        self.assertTrue(fake.closed)
        self.assertTrue(brain.turns[-1]["content"].startswith("Hola, Mr. C."))

    def test_ask_stream_cae_a_la_nube(self) -> None:
        brain = self.make(StreamingOllama([], fail=True), FakeCloud())
        self.assertEqual(list(brain.ask_stream("hola")), ["Desde la nube: hola."])

    def test_propose_stream_conversacion(self) -> None:
        brain = self.make(StreamingOllama(DELTAS))
        sentences, calls = brain.propose_stream("¿cómo estás?")
        self.assertEqual(calls, [])
        self.assertEqual(next(sentences), "Hola, Mr. C. Hoy estoy de maravilla, gracias.")
        self.assertEqual(list(sentences), ["¿Y tú qué tal?"])

    def test_dejar_de_generar_si_sigue_hablando(self) -> None:
        fake = StreamingOllama(DELTAS)
        brain = self.make(fake)
        brain.hold()
        sentences, calls = brain.propose_stream("cuéntame", stop=lambda: True)
        self.assertEqual((list(sentences), calls, brain.turns), ([], [], []))
        self.assertTrue(fake.closed)

    def test_propose_stream_acciones(self) -> None:
        tc = [{"function": {"name": "open_app", "arguments": {"name": "spotify"}}}]
        brain = self.make(StreamingOllama([""], tool_calls=tc))
        sentences, calls = brain.propose_stream("abre spotify y pon música")
        self.assertEqual(list(sentences), [])
        self.assertEqual(calls, [{"name": "open_app", "args": {"name": "spotify"}}])
        self.assertEqual(brain.turns[-1]["content"], "(acción)")

    def test_propose_stream_respuesta_corta_sin_frase_completa(self) -> None:
        brain = self.make(StreamingOllama(["Claro, Mr. C."]))
        sentences, calls = brain.propose_stream("hola")
        self.assertEqual((list(sentences), calls), (["Claro, Mr. C."], []))


FAKE_PIPER = textwrap.dedent("""\
    #!{python}
    import sys, wave, pathlib, itertools
    out = pathlib.Path(sys.argv[sys.argv.index("--output_dir") + 1])
    for n, line in enumerate(sys.stdin.buffer):
        text = line.decode("utf-8").strip()
        if text == "MUERE":
            sys.exit(1)
        path = out / f"{{n}}.wav"
        with wave.open(str(path), "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000)
            w.writeframes(b"\\x01\\x00" * (100 * len(text)))
        print(path, flush=True)
""")


class FakeOutputStream:
    writes: list[np.ndarray] = []

    def __init__(self, samplerate, channels, dtype):
        self.samplerate, self.active = samplerate, False

    def start(self):
        self.active = True

    def stop(self):
        self.active = False

    def abort(self):
        self.active = False

    def close(self):
        self.active = False

    def write(self, data):
        time.sleep(0.001)
        FakeOutputStream.writes.append(data)


class TestSpeakerPipeline(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        exe = self.tmp / "piper"
        exe.write_text(FAKE_PIPER.format(python=sys.executable))
        exe.chmod(exe.stat().st_mode | stat.S_IEXEC)
        voice = self.tmp / "voz.onnx"
        voice.write_bytes(b"")
        self._saved = (config.PIPER_EXE, config.PIPER_VOICE, config.TTS_ENGINE, config.TTS_ENABLED)
        config.PIPER_EXE, config.PIPER_VOICE = str(exe), str(voice)
        config.TTS_ENGINE, config.TTS_ENABLED = "piper", True
        FakeOutputStream.writes = []
        fake_sd = types.SimpleNamespace(OutputStream=FakeOutputStream)
        self._sd = patch.dict(sys.modules, {"sounddevice": fake_sd})
        self._sd.start()

    def tearDown(self) -> None:
        self._sd.stop()
        config.PIPER_EXE, config.PIPER_VOICE, config.TTS_ENGINE, config.TTS_ENABLED = self._saved

    @unittest.skipIf(sys.platform == "win32", "el piper falso es un script con shebang")
    def test_un_solo_proceso_para_varias_frases(self) -> None:
        speaker = tts.Speaker()
        try:
            proc = speaker._piper._proc
            speaker.feed("Primera frase.")
            speaker.feed("Segunda frase, un poco más larga.")
            self.assertTrue(speaker.is_playing())
            self.assertTrue(speaker.wait(10))
            self.assertIs(speaker._piper._proc, proc)
            total = sum(len(w) for w in FakeOutputStream.writes)
            self.assertEqual(total, 100 * (len("Primera frase.") + len("Segunda frase, un poco más larga.")))
            self.assertIsNotNone(speaker.first_audio_at)
        finally:
            speaker.close()

    @unittest.skipIf(sys.platform == "win32", "el piper falso es un script con shebang")
    def test_reinicia_piper_si_muere(self) -> None:
        speaker = tts.Speaker()
        try:
            first = speaker._piper._proc
            with patch.object(tts.Speaker, "_edge_pcm", return_value=(np.zeros(10, np.float32), 16000)):
                speaker.feed("MUERE")
                self.assertTrue(speaker.wait(10))
            speaker.feed("Sigo vivo.")
            self.assertTrue(speaker.wait(10))
            self.assertIsNot(speaker._piper._proc, first)
        finally:
            speaker.close()

    @unittest.skipIf(sys.platform == "win32", "el piper falso es un script con shebang")
    def test_stop_vacia_la_cola(self) -> None:
        speaker = tts.Speaker()
        try:
            for i in range(20):
                speaker.feed(f"Frase número {i} para llenar la cola.")
            speaker.stop()
            self.assertFalse(speaker.is_playing())
            self.assertTrue(speaker.wait(1))
        finally:
            speaker.close()

    @unittest.skipIf(sys.platform == "win32", "el piper falso es un script con shebang")
    def test_las_frases_comunes_se_sintetizan_una_vez(self) -> None:
        with patch.object(tts.Speaker, "_render", autospec=True,
                          return_value=(np.ones(10, np.int16), 16000)) as render:
            speaker = tts.Speaker()
            try:
                for _ in range(3):
                    speaker.feed("Listo.")
                self.assertTrue(speaker.wait(10))
            finally:
                speaker.close()
        self.assertEqual([c.args[1] for c in render.call_args_list].count("Listo."), 1)

    def test_limpia_markdown(self) -> None:
        self.assertEqual(tts.clean_for_speech("**Hola** _Mr. C_ `x`"), "Hola Mr. C x")


class TestMetrics(unittest.TestCase):
    def test_el_reloj_arranca_al_terminar_la_voz(self) -> None:
        timer = metrics.TurnTimer(ended_at=time.perf_counter() - 0.3)
        timer.mark("silence")
        self.assertGreaterEqual(timer.finish()["silence"], 300)


if __name__ == "__main__":
    unittest.main()
