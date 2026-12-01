import os
import sys
import threading
import unittest
from unittest.mock import patch

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from neo import assistant, config, safety
from neo.system import pc_control

AUDIO = np.zeros(1600, dtype=np.float32)


class FakeTranscriber:
    device = "cpu"

    def __init__(self):
        self.next = ""

    def transcribe(self, _audio):
        return self.next


class FakeSpeaker:
    def __init__(self):
        self.said: list[str] = []
        self.fed: list[str] = []

    def say(self, text):
        self.said.append(text)

    def play_async(self, text):
        self.said.append(text)

    def feed(self, text):
        self.fed.append(text)

    def is_playing(self):
        return False

    def wait(self, timeout=None):
        return True

    def stop(self):
        pass

    def close(self):
        pass


class FakeBrain:
    def __init__(self, propose=("", []), stream=()):
        self._propose = propose
        self._stream = list(stream)
        self.pending = None

    def describe(self):
        return "fake"

    def propose_raw(self, text, hints=""):
        return self._propose

    def ask(self, text):
        return "respuesta"

    def ask_stream(self, text):
        yield from self._stream

    def propose_stream(self, text, hints=""):
        content, calls = self._propose
        if calls:
            return iter(()), calls
        return iter(self._stream or ([content] if content else [])), []


class AssistantTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self._saved = {k: getattr(config, k) for k in (
            "BARGEIN_ENABLED", "LEARNING_ENABLED", "SECURITY_AUDIT", "AGENT_ENABLED",
            "FOLLOWUP_SECONDS", "STREAM_TTS", "METRICS_ENABLED",
        ) if hasattr(config, k)}
        config.BARGEIN_ENABLED = False
        config.LEARNING_ENABLED = False
        config.SECURITY_AUDIT = False
        config.AGENT_ENABLED = True
        config.FOLLOWUP_SECONDS = 0
        config.STREAM_TTS = True
        config.METRICS_ENABLED = False
        self.events: list[tuple[str, str]] = []
        self.a = assistant.Assistant(lambda k, p: self.events.append((k, p)))
        self.a.transcriber = FakeTranscriber()
        self.a.speaker = FakeSpeaker()
        self.a.brain = FakeBrain()

    def tearDown(self) -> None:
        for k, v in self._saved.items():
            setattr(config, k, v)

    def say(self, text: str) -> None:
        self.a.transcriber.next = text
        self.a.handle_utterance(AUDIO)

    def spoken(self) -> list[str]:
        return self.a.speaker.said + self.a.speaker.fed

    def kinds(self, kind: str) -> list[str]:
        return [p for k, p in self.events if k == kind]


class TestRouting(AssistantTestCase):
    def test_sin_wake_word_no_responde(self) -> None:
        self.say("sube el volumen")
        self.assertEqual(self.kinds("user"), [])
        self.assertEqual(self.spoken(), [])

    def test_orden_simple_va_por_regex(self) -> None:
        with patch.object(pc_control, "set_volume", return_value="Volumen al 62 por ciento."):
            self.say("Neo, sube el volumen")
        self.assertEqual(self.kinds("user"), ["sube el volumen"])
        self.assertEqual(self.spoken(), ["Volumen al 62 por ciento."])

    def test_solo_wake_word_pregunta(self) -> None:
        self.say("Neo")
        self.assertEqual(self.spoken(), ["¿Dime, Mr. C?"])


class TestConfirmation(AssistantTestCase):
    def test_high_exige_confirmo(self) -> None:
        with patch.object(pc_control, "shutdown_pc", return_value="Apagando la PC.") as off, \
             patch.object(assistant.voiceid, "is_owner", return_value=True):
            self.say("Neo apaga la computadora")
            self.assertIn("confirmo", self.spoken()[-1])
            self.assertEqual(self.a.pending.tier, safety.HIGH)
            self.assertEqual(self.events[-1], ("state", "awaiting"))
            self.say("confirmo")
            off.assert_called_once()
        self.assertIsNone(self.a.pending)
        self.assertEqual(self.spoken()[-1], "Apagando la PC.")

    def test_high_rechaza_voz_ajena(self) -> None:
        with patch.object(pc_control, "shutdown_pc") as off, \
             patch.object(assistant.voiceid, "is_owner", return_value=False):
            self.say("Neo apaga la computadora")
            self.say("confirmo")
            off.assert_not_called()
        self.assertIn("No reconozco tu voz", self.spoken()[-1])

    def test_no_cancela(self) -> None:
        with patch.object(pc_control, "close_app") as close:
            self.say("Neo cierra spotify")
            self.say("no")
            close.assert_not_called()
        self.assertIsNone(self.a.pending)
        self.assertEqual(self.spoken()[-1], "Entendido, Mr. C. Lo dejo así.")

    def test_panico_limpia_lo_pendiente(self) -> None:
        self.say("Neo cierra spotify")
        self.say("detente")
        self.assertIsNone(self.a.pending)
        self.assertIn("Cancelado", self.spoken()[-1])


class TestTypedInput(AssistantTestCase):
    def test_texto_no_necesita_wake_word(self) -> None:
        with patch.object(pc_control, "set_volume", return_value="Volumen al 62 por ciento."):
            self.a.handle_text("sube el volumen")
        self.assertEqual(self.kinds("user"), ["sube el volumen"])
        self.assertEqual(self.spoken(), ["Volumen al 62 por ciento."])

    def test_texto_quita_la_wake_word(self) -> None:
        with patch.object(pc_control, "set_volume", return_value="ok"):
            self.a.handle_text("Neo, sube el volumen")
        self.assertEqual(self.kinds("user"), ["sube el volumen"])

    def test_high_no_se_confirma_por_texto(self) -> None:
        with patch.object(pc_control, "shutdown_pc") as off, \
             patch.object(assistant.voiceid, "is_owner", return_value=True):
            self.a.handle_text("apaga la computadora")
            self.a.handle_text("confirmo")
            off.assert_not_called()
        self.assertIn("solo por voz", self.spoken()[-1])

    def test_turno_emite_latencia(self) -> None:
        with patch.object(pc_control, "set_volume", return_value="ok"):
            self.say("Neo, sube el volumen")
        self.assertTrue(self.kinds("latency"))


class TestAgent(AssistantTestCase):
    def test_plan_compuesto_se_confirma_y_ejecuta(self) -> None:
        calls = [{"name": "open_app", "args": {"name": "spotify"}},
                 {"name": "media_control", "args": {"action": "play"}}]
        self.a.brain = FakeBrain(propose=("", calls))
        with patch.object(pc_control, "open_app", return_value="ok") as opener, \
             patch.object(pc_control, "media_control", return_value="ok") as media:
            self.say("Neo abre spotify y pon música")
            self.assertIn("¿Lo hago", self.spoken()[-1])
            self.say("sí")
            opener.assert_called_once_with("spotify")
            media.assert_called_once_with("play")
        self.assertTrue(self.spoken()[-1].startswith("Listo:"))


class TestStreaming(AssistantTestCase):
    def test_conversacion_se_dice_frase_por_frase(self) -> None:
        self.a.brain = FakeBrain(stream=["Hola, Mr. C, qué gusto oírte.", "Hoy hace buen día."])
        self.say("Neo, ¿cómo estás hoy?")
        self.assertEqual(self.a.speaker.fed, ["Hola, Mr. C, qué gusto oírte.", "Hoy hace buen día."])
        self.assertEqual(self.kinds("neo_chunk"), self.a.speaker.fed)
        self.assertEqual(self.kinds("neo")[-1], "Hola, Mr. C, qué gusto oírte. Hoy hace buen día.")
        self.assertFalse(self.a.speaking)

    def test_stream_vacio_pide_repetir(self) -> None:
        self.a.brain = FakeBrain(stream=[])
        self.say("Neo, cuéntame algo")
        self.assertEqual(self.spoken(), ["¿Me lo repites, Mr. C?"])

    def test_stream_desactivado_usa_respuesta_completa(self) -> None:
        config.STREAM_TTS = False
        self.a.brain = FakeBrain(propose=("Todo bien, Mr. C.", []))
        self.say("Neo, ¿cómo estás hoy?")
        self.assertEqual(self.a.speaker.said, ["Todo bien, Mr. C."])
        self.assertEqual(self.a.speaker.fed, [])

    def test_barge_in_corta_el_stream(self) -> None:
        config.BARGEIN_ENABLED = True
        a = self.a

        class Interrupting(FakeSpeaker):
            def __init__(self):
                super().__init__()
                self.log: list[str] = []

            def feed(self, text):
                super().feed(text)
                self.log.append(text)

            def is_playing(self):
                return bool(self.fed) and "stop" not in self.log

            def stop(self):
                self.log.append("stop")

        a.speaker = Interrupting()
        stopped = threading.Event()

        def sentences():
            yield "Primera frase bastante larga."
            a.transcriber.next = "Neo para"
            a.bargein_q.put(AUDIO)
            stopped.wait(2)
            yield "Segunda frase que no debe sonar."

        a.brain = FakeBrain()
        a.brain.propose_stream = lambda text, hints="": (sentences(), [])
        real_stop = a.speaker.stop

        def stop_and_signal():
            real_stop()
            stopped.set()

        a.speaker.stop = stop_and_signal
        self.say("Neo, cuéntame una historia")
        # Lo último que pasa en el altavoz es un stop: nada suena tras el barge-in.
        self.assertEqual(a.speaker.log[0], "Primera frase bastante larga.")
        self.assertEqual(a.speaker.log[-1], "stop")
        self.assertEqual(a.utterances.qsize(), 1)

if __name__ == "__main__":
    unittest.main()
