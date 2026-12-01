import os
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from neo.brain import intents
from neo.memory import reminders


class TestIntentsNuevos(unittest.TestCase):
    def _cmd(self, text):
        c = intents.parse(text)
        self.assertIsNotNone(c, f"no se reconoció: {text!r}")
        return c

    def test_abre_dominio_es_url(self) -> None:
        c = self._cmd("abre github.com")
        self.assertEqual(c.action, "open_url")
        self.assertEqual(c.args["url"], "github.com")

    def test_abre_pagina_de_x(self) -> None:
        c = self._cmd("abre la página de youtube")
        self.assertEqual(c.action, "open_url")
        self.assertEqual(c.args["url"], "youtube")

    def test_abre_app_sigue_siendo_app(self) -> None:
        c = self._cmd("abre spotify")
        self.assertEqual(c.action, "open_app")
        self.assertEqual(c.args["name"], "spotify")

    def test_clima_con_ciudad(self) -> None:
        c = self._cmd("qué clima hace en Panamá")
        self.assertEqual(c.action, "get_weather")
        self.assertEqual(c.args["city"], "Panamá")

    def test_busqueda_web(self) -> None:
        c = self._cmd("busca en internet recetas de pan")
        self.assertEqual(c.action, "web_search")
        self.assertIn("recetas", c.args["query"])

    def test_buscar_archivo(self) -> None:
        c = self._cmd("busca el archivo informe")
        self.assertEqual(c.action, "search_files")
        self.assertEqual(c.args["query"], "informe")

    def test_mostrar_escritorio(self) -> None:
        c = self._cmd("muéstrame el escritorio")
        self.assertEqual(c.action, "show_desktop")

    def test_recordatorio_enruta_a_reminders(self) -> None:
        c = self._cmd("recuérdame en 10 minutos sacar la ropa")
        with patch.object(reminders, "schedule_from_voice", return_value="OK") as m:
            self.assertEqual(c.run(), "OK")
        m.assert_called_once()


if __name__ == "__main__":
    unittest.main()
