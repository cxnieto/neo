import os
import sys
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


class AssistantTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self._saved = {k: getattr(config, k) for k in (
            "BARGEIN_ENABLED", "LEARNING_ENABLED", "SECURITY_AUDIT", "AGENT_ENABLED",
            "FOLLOWUP_SECONDS", "STREAM_TTS",
        ) if hasattr(config, k)}
        config.BARGEIN_ENABLED = False
        config.LEARNING_ENABLED = False
        config.SECURITY_AUDIT = False
        config.AGENT_ENABLED = True
        config.FOLLOWUP_SECONDS = 0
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


if __name__ == "__main__":
    unittest.main()
