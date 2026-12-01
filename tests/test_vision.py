import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from neo import config
from neo.system import vision


class _FakeClient:
    """Cliente Ollama falso: distingue VLM vs cerebro por el modelo."""

    def __init__(self, vlm_text="A login form with a total of 50 dollars.",
                 es_text="En tu pantalla hay un formulario, Mr. C.", raise_exc=None):
        self.vlm_text = vlm_text
        self.es_text = es_text
        self.raise_exc = raise_exc

    def chat(self, model, messages, options=None, keep_alive=None):
        if self.raise_exc is not None:
            raise self.raise_exc
        content = self.vlm_text if model == config.VISION_MODEL else self.es_text
        return {"message": {"content": content}}


class TestVision(unittest.TestCase):
    def setUp(self) -> None:
        self._orig_client = vision._CLIENT
        self._orig_capture = vision.capture
        config.VISION_ENABLED = True
        vision.capture = lambda: b"fake-png-bytes"

    def tearDown(self) -> None:
        vision._CLIENT = self._orig_client
        vision.capture = self._orig_capture
        config.VISION_ENABLED = True

    def test_desactivada(self) -> None:
        config.VISION_ENABLED = False
        self.assertIn("desactivada", vision.look("qué ves").lower())

    def test_modelo_no_descargado(self) -> None:
        vision._CLIENT = _FakeClient(raise_exc=Exception("model 'moondream' not found, try pulling it"))
        out = vision.look("qué ves")
        self.assertIn("moondream", out)
        self.assertIn("instalada", out.lower())

    def test_dos_etapas(self) -> None:
        vision._CLIENT = _FakeClient(
            vlm_text="A spreadsheet with a total of 50 dollars.",
            es_text="En tu pantalla hay una hoja de cálculo con un total de 50 dólares, Mr. C.",
        )
        out = vision.look("¿cuánto es el total?")
        self.assertIn("hoja de cálculo", out)

    @unittest.skipUnless(sys.platform == "win32", "requiere pantalla de Windows")
    def test_captura_real_devuelve_bytes(self) -> None:
        vision.capture = self._orig_capture  # usa la captura real
        data = vision.capture()
        self.assertIsInstance(data, bytes)
        self.assertGreater(len(data), 0)


class TestIntentsVision(unittest.TestCase):
    def setUp(self) -> None:
        from neo.brain import intents
        self.intents = intents
        config.VISION_ENABLED = True
        vision._CLIENT = _FakeClient()
        self._orig_capture = vision.capture
        vision.capture = lambda: b"x"

    def tearDown(self) -> None:
        vision.capture = self._orig_capture
        vision._CLIENT = None

    def test_reconoce_frases_de_vision(self) -> None:
        for frase in ("qué hay en mi pantalla", "lee la pantalla",
                      "describe la pantalla", "qué estoy viendo"):
            cmd = self.intents.parse(frase)
            self.assertIsNotNone(cmd, frase)
            self.assertEqual(cmd.mode, "do")

    def test_captura_no_es_vision(self) -> None:
        # "toma una captura" debe seguir siendo screenshot, no visión
        cmd = self.intents.parse("toma una captura")
        self.assertIsNotNone(cmd)


if __name__ == "__main__":
    unittest.main()
