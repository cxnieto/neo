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


class FakeCloud:
    def __init__(self, reply="Desde la nube: hola."):
        self.reply, self.asked = reply, []

    def ask(self, text):
        self.asked.append(text)
        return self.reply


class BrainTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self._saved = {k: getattr(config, k) for k in (
            "CONVERSATION_ENABLED", "MEMORY_ENABLED", "BRAIN_BACKEND", "GROQ_API_KEY",
            "HISTORY_TURNS", "OLLAMA_KEEP_ALIVE", "OLLAMA_NUM_CTX",
        )}
        config.CONVERSATION_ENABLED = False
        config.MEMORY_ENABLED = False
        config.BRAIN_BACKEND = "ollama"
        config.GROQ_API_KEY = ""
        config.HISTORY_TURNS = 3
        config.OLLAMA_KEEP_ALIVE = -1.0
        config.OLLAMA_NUM_CTX = 4096

    def tearDown(self) -> None:
        for k, v in self._saved.items():
            setattr(config, k, v)

    def make(self, ollama=None, cloud=None) -> llm.Brain:
        with patch.object(llm, "connect_ollama", return_value=ollama), \
             patch.object(llm.cloud, "available", return_value=cloud is not None), \
             patch.object(llm.cloud, "Cloud", return_value=cloud):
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
        self.assertLessEqual(len(brain.turns), 6)
        messages = fake.calls[-1]["messages"]
        self.assertEqual(messages[0]["role"], "system")
        self.assertEqual(messages[-1]["content"], "pregunta 9")

    def test_el_prefijo_del_prompt_casi_siempre_se_reutiliza(self) -> None:
        """Ollama reaprovecha lo ya leído solo si el prompt empieza igual que el anterior."""
        config.HISTORY_TURNS = 12
        fake = FakeOllama()
        brain = self.make(fake)
        for i in range(40):
            brain.propose_raw(f"pregunta {i}", hints=f"ejemplo {i}")
        sent = [c["messages"] for c in fake.calls]
        kept = sum(b[:len(a) - 1] == a[:-1] for a, b in zip(sent, sent[1:], strict=False))
        self.assertGreaterEqual(kept, 34)
        self.assertEqual({m[0]["content"] for m in sent}, {sent[0][0]["content"]})

    def test_la_nube_recibe_solo_la_pregunta(self) -> None:
        cloud = FakeCloud()
        brain = self.make(FakeOllama(fail=True), cloud)
        brain.turns = [{"role": "user", "content": "algo privado"}]
        text, calls = brain.propose_raw("¿cómo estás?")
        self.assertEqual((text, calls, brain.backend), (cloud.reply, [], "cloud"))
        self.assertEqual(cloud.asked, ["¿cómo estás?"])

    def test_los_documentos_nunca_van_a_la_nube(self) -> None:
        cloud = FakeCloud()
        brain = self.make(FakeOllama(fail=True), cloud)
        with self.assertRaises(ConnectionError):
            list(brain.stream_private([{"role": "user", "content": "mi pdf"}]))
        self.assertEqual(cloud.asked, [])

    def test_sin_respaldo_dice_que_paso(self) -> None:
        brain = self.make(FakeOllama(fail=True))
        text, _ = brain.propose_raw("¿cómo estás?")
        self.assertIn("modelo local falló", text)
        self.assertEqual(brain.backend, "none")

    def test_avisa_si_falta_el_modelo(self) -> None:
        class Missing(FakeOllama):
            def generate(self, **kwargs):
                raise type("ResponseError", (Exception,), {"status_code": 404})()

        self.assertIn("Me falta el modelo", self.make(Missing()).trouble)

    def test_un_borrador_descartado_no_deja_rastro(self) -> None:
        brain = self.make(FakeOllama())
        brain.hold()
        brain.ask("frase a medias")
        brain.discard()
        self.assertEqual(brain.turns, [])
        brain.hold()
        brain.ask("frase completa")
        brain.commit()
        self.assertEqual(brain.turns[0]["content"], "frase completa")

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
