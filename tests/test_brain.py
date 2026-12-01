import os
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from neo import config
from neo.brain import llm


class FakeOllama:
    def __init__(self, reply="Hola, Mr. C.", fail=False, tool_calls=None):
        self.reply, self.fail, self.tool_calls = reply, fail, tool_calls
        self.calls: list[dict] = []
        self.generated: list[dict] = []

    def list(self):
        return []

    def generate(self, **kwargs):
        self.generated.append(kwargs)
        return {}

    def chat(self, **kwargs):
        self.calls.append({**kwargs, "messages": list(kwargs["messages"])})
        if self.fail:
            raise ConnectionError("ollama caído")
        return {"message": {"role": "assistant", "content": self.reply,
                            "tool_calls": self.tool_calls}}


class FakeGroq:
    def __init__(self, reply="Respuesta por Groq."):
        self.reply = reply
        self.chat = self
        self.completions = self

    def create(self, **kwargs):
        msg = type("M", (), {"content": self.reply})
        choice = type("C", (), {"message": msg})
        return type("R", (), {"choices": [choice]})


class BrainTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self._saved = {k: getattr(config, k) for k in (
            "CONVERSATION_ENABLED", "MEMORY_ENABLED", "BRAIN_BACKEND", "GROQ_API_KEY",
            "BRAIN_FALLBACK_GROQ",
            "HISTORY_TURNS", "OLLAMA_KEEP_ALIVE", "OLLAMA_NUM_CTX",
        )}
        config.CONVERSATION_ENABLED = False
        config.MEMORY_ENABLED = False
        config.BRAIN_BACKEND = "ollama"
        config.GROQ_API_KEY = ""
        config.BRAIN_FALLBACK_GROQ = True  # independiente del .env local
        config.HISTORY_TURNS = 3
        config.OLLAMA_KEEP_ALIVE = -1.0
        config.OLLAMA_NUM_CTX = 4096

    def tearDown(self) -> None:
        for k, v in self._saved.items():
            setattr(config, k, v)

    def make(self, ollama=None, groq=None) -> llm.Brain:
        with patch.object(llm.Brain, "_init_ollama", return_value=ollama), \
             patch.object(llm.Brain, "_init_groq", return_value=groq):
            if groq is not None:
                config.GROQ_API_KEY = "gsk_test"
            return llm.Brain()


class TestBrain(BrainTestCase):
    def test_precarga_el_modelo_con_keep_alive(self) -> None:
        fake = FakeOllama()
        self.make(fake)
        self.assertEqual(fake.generated[0]["keep_alive"], -1.0)
        self.assertEqual(fake.generated[0]["prompt"], "")

    def test_cada_llamada_lleva_keep_alive_y_num_ctx(self) -> None:
        fake = FakeOllama()
        brain = self.make(fake)
        brain.ask("hola")
        call = fake.calls[-1]
        self.assertEqual(call["keep_alive"], -1.0)
        self.assertEqual(call["options"]["num_ctx"], 4096)

    def test_historial_acotado_y_system_siempre_primero(self) -> None:
        fake = FakeOllama()
        brain = self.make(fake)
        for i in range(10):
            brain.ask(f"pregunta {i}")
        self.assertEqual(len(brain.turns), 6)
        messages = fake.calls[-1]["messages"]
        self.assertEqual(messages[0]["role"], "system")
        self.assertEqual(messages[-1]["content"], "pregunta 9")
        self.assertEqual(len(messages), 1 + 6 + 1)

    def test_agente_cae_a_groq_si_ollama_falla(self) -> None:
        brain = self.make(FakeOllama(fail=True), FakeGroq())
        text, calls = brain.propose_raw("¿cómo estás?")
        self.assertEqual(text, "Respuesta por Groq.")
        self.assertEqual(calls, [])
        self.assertEqual(brain.backend, "groq")

    def test_agente_sin_respaldo_propaga_el_error(self) -> None:
        brain = self.make(FakeOllama(fail=True))
        with self.assertRaises(RuntimeError):
            brain.propose_raw("¿cómo estás?")

    def test_agente_normaliza_tool_calls(self) -> None:
        calls = [{"function": {"name": "open_app", "arguments": '{"name": "spotify"}'}}]
        brain = self.make(FakeOllama(reply="", tool_calls=calls))
        text, out = brain.propose_raw("abre spotify y pon música")
        self.assertEqual(out, [{"name": "open_app", "args": {"name": "spotify"}}])
        self.assertEqual(brain.turns[-1]["content"], "(acción)")


class TestKeepAliveParse(unittest.TestCase):
    def test_numero_y_duracion(self) -> None:
        self.assertEqual(config._keep_alive("-1"), -1.0)
        self.assertEqual(config._keep_alive("10m"), "10m")


if __name__ == "__main__":
    unittest.main()
