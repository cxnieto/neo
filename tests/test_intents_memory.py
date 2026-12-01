import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from neo import config
from neo.brain import intents
from neo.memory import facts as memory


class TestIntentsMemory(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        tmp.close()
        self.path = tmp.name
        config.MEMORY_ENABLED = True
        memory._INSTANCE = memory.Memory(self.path)

    def tearDown(self) -> None:
        memory._INSTANCE = None
        os.unlink(self.path)

    def test_recuerda_guarda_el_hecho(self) -> None:
        cmd = intents.parse("recuerda que mi color favorito es el azul")
        self.assertIsNotNone(cmd)
        self.assertEqual(cmd.mode, "do")
        reply = cmd.run()
        self.assertIn("recordar", reply.lower())
        facts = memory.get().all()
        self.assertEqual(len(facts), 1)
        self.assertIn("color favorito", facts[0].content)
        self.assertIn("azul", facts[0].content)

    def test_memoriza_quita_que_inicial(self) -> None:
        intents.parse("memoriza que vivo en Burunga").run()
        self.assertEqual(memory.get().all()[0].content, "vivo en Burunga")

    def test_olvida_lo_de(self) -> None:
        intents.parse("recuerda que me gusta el café").run()
        cmd = intents.parse("olvida lo de me gusta el café")
        cmd.run()
        self.assertEqual(len(memory.get().all()), 0)

    def test_que_recuerdas(self) -> None:
        intents.parse("recuerda que juego fútbol").run()
        cmd = intents.parse("qué recuerdas de mí")
        self.assertIsNotNone(cmd)
        self.assertIn("fútbol", cmd.run())

    def test_no_rompe_abrir_app(self) -> None:
        cmd = intents.parse("abre Spotify")
        self.assertIsNotNone(cmd)
        self.assertEqual(cmd.mode, "do")
        self.assertEqual(cmd.action, "open_app")
        self.assertEqual(cmd.args, {"name": "spotify"})

    def test_apagar_lleva_action(self) -> None:
        cmd = intents.parse("apaga la computadora")
        self.assertIsNotNone(cmd)
        self.assertEqual(cmd.mode, "confirm")
        self.assertEqual(cmd.action, "shutdown_pc")

    def test_memoria_sin_action(self) -> None:
        cmd = intents.parse("recuerda que vivo en Burunga")
        self.assertEqual(cmd.action, "")

    def test_pregunta_no_se_confunde_con_guardar(self) -> None:
        # "¿qué recuerdas...?" no debe guardar un hecho
        cmd = intents.parse("qué recuerdas de mí")
        cmd.run()
        self.assertEqual(len(memory.get().all()), 0)


if __name__ == "__main__":
    unittest.main()
