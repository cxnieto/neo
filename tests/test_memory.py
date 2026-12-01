import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from neo import config
from neo.memory import facts as memory


class TestRecallVoz(unittest.TestCase):
    """recall() no debe recitar 50 hechos en voz: lee unos pocos y resume el resto."""

    def setUp(self) -> None:
        tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        tmp.close()
        self.path = tmp.name
        config.MEMORY_ENABLED = True
        config.MEMORY_RECALL_SPOKEN = 3
        memory._INSTANCE = memory.Memory(self.path)

    def tearDown(self) -> None:
        memory._INSTANCE = None
        os.unlink(self.path)

    def test_resume_el_resto(self) -> None:
        for i in range(10):
            memory.get().add(f"hecho numero {i}")
        frase = memory.recall()
        self.assertIn("7 cosas más", frase)  # 10 - 3 leídos
        self.assertEqual(frase.count(";"), 3)  # 2 separadores + el del resumen

    def test_pocos_no_resume(self) -> None:
        memory.get().add("solo un hecho")
        frase = memory.recall()
        self.assertNotIn("más", frase)


class TestMemory(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        tmp.close()
        self.path = tmp.name
        self.mem = memory.Memory(self.path)

    def tearDown(self) -> None:
        os.unlink(self.path)

    def test_add_and_all(self) -> None:
        fid = self.mem.add("mi color favorito es el azul")
        self.assertGreater(fid, 0)
        facts = self.mem.all()
        self.assertEqual(len(facts), 1)
        self.assertIn("azul", facts[0].content)

    def test_dedup_ignora_tildes_y_mayusculas(self) -> None:
        a = self.mem.add("Mi cumpleaños es el 3 de mayo")
        b = self.mem.add("mi cumpleanos   es el 3 de mayo")
        self.assertEqual(a, b)
        self.assertEqual(len(self.mem.all()), 1)

    def test_forget_borra_coincidencias(self) -> None:
        self.mem.add("me gusta el café")
        self.mem.add("juego fútbol los domingos")
        removed = self.mem.forget("cafe")
        self.assertEqual(len(removed), 1)
        self.assertEqual(len(self.mem.all()), 1)

    def test_forget_sin_coincidencia(self) -> None:
        self.mem.add("hola")
        self.assertEqual(self.mem.forget("xyz"), [])
        self.assertEqual(len(self.mem.all()), 1)

    def test_prompt_block(self) -> None:
        self.assertEqual(self.mem.as_prompt_block(), "")
        self.mem.add("vivo en Burunga, Panamá")
        block = self.mem.as_prompt_block()
        self.assertIn("Burunga", block)
        self.assertIn("Mr. C", block)

    def test_add_vacio_no_inserta(self) -> None:
        self.assertEqual(self.mem.add("   "), 0)
        self.assertEqual(len(self.mem.all()), 0)


if __name__ == "__main__":
    unittest.main()
