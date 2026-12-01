import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from neo.brain import persona


def _write(data) -> str:
    tmp = tempfile.NamedTemporaryFile(suffix=".json", delete=False, mode="w", encoding="utf-8")
    if isinstance(data, str):
        tmp.write(data)
    else:
        json.dump(data, tmp)
    tmp.close()
    return tmp.name


class TestPersonaLoad(unittest.TestCase):
    def test_sin_archivo_usa_defaults(self):
        p = persona.load("C:/ruta/que/no/existe_123.json")
        self.assertEqual(p["name"], "NEO")
        self.assertEqual(p["user_address"], "Mr. C")

    def test_archivo_valido(self):
        path = _write({"name": "JARVIS", "user_address": "jefe", "tone": ["formal"]})
        try:
            p = persona.load(path)
        finally:
            os.unlink(path)
        self.assertEqual(p["name"], "JARVIS")
        self.assertEqual(p["user_address"], "jefe")
        self.assertEqual(p["tone"], ["formal"])

    def test_parcial_hace_merge(self):
        path = _write({"user_address": "capitán"})
        try:
            p = persona.load(path)
        finally:
            os.unlink(path)
        self.assertEqual(p["user_address"], "capitán")
        self.assertEqual(p["name"], "NEO")          # default conservado
        self.assertEqual(p["language"], "español")  # default conservado

    def test_json_invalido_no_crashea(self):
        path = _write("{ esto no es json }")
        try:
            p = persona.load(path)
        finally:
            os.unlink(path)
        self.assertEqual(p["name"], "NEO")


class TestPersonaPrompts(unittest.TestCase):
    def test_system_prompt(self):
        path = _write({"name": "JARVIS", "user_address": "jefe"})
        try:
            s = persona.system_prompt(path)
        finally:
            os.unlink(path)
        self.assertIn("JARVIS", s)
        self.assertIn("jefe", s)
        self.assertIn("no ejecutas acciones", s)  # regla conversacional clave

    def test_agent_prompt_menciona_herramientas(self):
        s = persona.agent_prompt("C:/no/existe_999.json")  # usa defaults
        self.assertIn("NEO", s)
        self.assertIn("Mr. C", s)
        self.assertIn("herramientas", s)


if __name__ == "__main__":
    unittest.main()
