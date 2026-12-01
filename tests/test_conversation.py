import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from neo.memory import conversation


class TestConversation(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        tmp.close()
        self.path = tmp.name
        self.c = conversation.Conversation(self.path)

    def tearDown(self) -> None:
        os.unlink(self.path)

    def test_append_y_recent_en_orden(self) -> None:
        self.c.append("user", "hola")
        self.c.append("assistant", "qué tal")
        self.c.append("user", "bien")
        rows = self.c.recent(10)
        self.assertEqual([r["role"] for r in rows], ["user", "assistant", "user"])
        self.assertEqual(rows[0]["content"], "hola")

    def test_recent_limita_y_conserva_los_ultimos(self) -> None:
        for i in range(30):
            self.c.append("user", f"m{i}")
        rows = self.c.recent(5)
        self.assertEqual(len(rows), 5)
        self.assertEqual(rows[-1]["content"], "m29")

    def test_ignora_rol_invalido_y_vacio(self) -> None:
        self.c.append("system", "x")
        self.c.append("user", "   ")
        self.assertEqual(self.c.recent(10), [])

    def test_prune_conserva_solo_los_recientes(self) -> None:
        for i in range(10):
            self.c.append("user", f"m{i}")
        borrados = self.c.prune(3)
        self.assertEqual(borrados, 7)
        self.assertEqual(len(self.c.recent(100)), 3)


if __name__ == "__main__":
    unittest.main()
