import os
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from neo import config
from neo.system import web


class TestWeather(unittest.TestCase):
    def setUp(self) -> None:
        config.WEB_ENABLED = True

    def test_clima_formatea_temperatura_y_descripcion(self) -> None:
        def fake_get(url, params):
            if "geocoding" in url:
                return {"results": [{"name": "Panamá", "latitude": 9.0, "longitude": -79.5}]}
            return {"current": {"temperature_2m": 30.4, "weather_code": 2, "relative_humidity_2m": 70}}

        with patch.object(web, "_get", side_effect=fake_get):
            frase = web.weather("Panamá")
        self.assertIn("30 grados", frase)
        self.assertIn("parcialmente nublado", frase)

    def test_ciudad_inexistente(self) -> None:
        with patch.object(web, "_get", return_value={"results": []}):
            self.assertIn("No encontré", web.weather("Xyzzz"))

    def test_desactivado(self) -> None:
        config.WEB_ENABLED = False
        self.assertIn("desactivado", web.weather("Panamá"))
        config.WEB_ENABLED = True


class TestSearch(unittest.TestCase):
    def setUp(self) -> None:
        config.WEB_ENABLED = True

    def test_usa_abstract_text(self) -> None:
        with patch.object(web, "_get", return_value={"AbstractText": "Python es un lenguaje."}):
            self.assertEqual(web.web_search("python"), "Python es un lenguaje.")

    def test_cae_a_related_topics(self) -> None:
        data = {"AbstractText": "", "RelatedTopics": [{"Text": "Dato relacionado"}]}
        with patch.object(web, "_get", return_value=data):
            self.assertEqual(web.web_search("algo"), "Dato relacionado")

    def test_query_vacia(self) -> None:
        self.assertIn("Qué quieres", web.web_search("  "))


if __name__ == "__main__":
    unittest.main()
