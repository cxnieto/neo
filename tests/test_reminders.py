import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from neo.memory import reminders


class TestParseDelay(unittest.TestCase):
    def test_minutos_con_payload(self) -> None:
        out = reminders.parse_delay("recuérdame en 10 minutos sacar la ropa")
        self.assertIsNotNone(out)
        seconds, payload = out
        self.assertEqual(seconds, 600.0)
        self.assertEqual(payload, "sacar la ropa")

    def test_horas(self) -> None:
        seconds, _ = reminders.parse_delay("avísame en 2 horas")
        self.assertEqual(seconds, 7200.0)

    def test_quita_que_inicial(self) -> None:
        _, payload = reminders.parse_delay("recuérdame en 5 minutos que llame a mamá")
        self.assertEqual(payload, "llame a mamá")

    def test_sin_tiempo_es_none(self) -> None:
        self.assertIsNone(reminders.parse_delay("recuérdame algo"))


class TestReminders(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        tmp.close()
        self.path = tmp.name
        self.r = reminders.Reminders(self.path)

    def tearDown(self) -> None:
        os.unlink(self.path)

    def test_due_now_entrega_vencidos_una_sola_vez(self) -> None:
        self.r.add("ya vencido", datetime.now() - timedelta(seconds=1))
        self.r.add("futuro", datetime.now() + timedelta(hours=1))
        primera = self.r.due_now()
        self.assertEqual(primera, ["ya vencido"])
        # No se repite en la siguiente consulta.
        self.assertEqual(self.r.due_now(), [])


if __name__ == "__main__":
    unittest.main()
