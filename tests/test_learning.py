import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from neo import config
from neo.memory import learning

_PLAN = [
    {"name": "open_app", "args": {"name": "spotify"}},
    {"name": "media_control", "args": {"action": "play"}},
]


class TestExperiences(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        tmp.close()
        self.path = tmp.name
        self.l = learning.Learning(self.path)

    def tearDown(self) -> None:
        os.unlink(self.path)

    def test_hints_de_aprobada_relevante(self) -> None:
        self.l.record("pon música para concentrarme", _PLAN, "ok")
        hints = self.l.hints_for("ponme algo para concentrarme")
        self.assertIn("spotify", hints)
        self.assertIn("open_app", hints)

    def test_sin_match_no_hay_hints(self) -> None:
        self.l.record("pon música para concentrarme", _PLAN, "ok")
        self.assertEqual(self.l.hints_for("apaga la computadora"), "")

    def test_rechazadas_y_fallidas_excluidas(self) -> None:
        self.l.record("abre el correo", _PLAN, "rejected")
        self.l.record("abre el correo", _PLAN, "failed")
        self.assertEqual(self.l.hints_for("abre el correo"), "")

    def test_no_guarda_sin_pasos(self) -> None:
        self.l.record("algo", [], "ok")
        self.assertEqual(self.l.hints_for("algo"), "")


class TestAliases(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        tmp.close()
        self.path = tmp.name
        self.l = learning.Learning(self.path)

    def tearDown(self) -> None:
        os.unlink(self.path)

    def test_resuelve_con_y_sin_articulo(self) -> None:
        self.l.add_alias("el navegador", "Brave")
        self.assertEqual(self.l.resolve_alias("navegador"), "Brave")
        self.assertEqual(self.l.resolve_alias("el navegador"), "Brave")

    def test_sin_alias_devuelve_none(self) -> None:
        self.assertIsNone(self.l.resolve_alias("la calculadora"))

    def test_forget(self) -> None:
        self.l.add_alias("el navegador", "Brave")
        self.assertTrue(self.l.forget_alias("navegador"))
        self.assertIsNone(self.l.resolve_alias("navegador"))
        self.assertFalse(self.l.forget_alias("navegador"))


class TestIntentsAlias(unittest.TestCase):
    def setUp(self) -> None:
        from neo.brain import (
            intents,  # importa pc_control/learning; aquí ya está todo cableado
        )
        self.intents = intents
        tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        tmp.close()
        self.path = tmp.name
        config.LEARNING_ENABLED = True
        learning._INSTANCE = learning.Learning(self.path)

    def tearDown(self) -> None:
        learning._INSTANCE = None
        os.unlink(self.path)

    def test_ensena_alias(self) -> None:
        cmd = self.intents.parse("cuando diga el navegador abre Brave")
        self.assertIsNotNone(cmd)
        reply = cmd.run()
        self.assertIn("Aprendido", reply)
        self.assertEqual(learning.get().resolve_alias("navegador"), "Brave")

    def test_olvida_alias_no_lo_confunde_con_memoria(self) -> None:
        learning.get().add_alias("el navegador", "Brave")
        cmd = self.intents.parse("olvida el alias el navegador")
        cmd.run()
        self.assertIsNone(learning.get().resolve_alias("navegador"))


class TestAppLauncherUsaAlias(unittest.TestCase):
    def test_open_app_resuelve_alias_primero(self) -> None:
        from neo.system import app_launcher

        opened = []
        orig_resolve = learning.resolve_alias
        orig_startfile = os.startfile if hasattr(os, "startfile") else None
        learning.resolve_alias = lambda name: "calculadora"
        os.startfile = lambda target: opened.append(target)  # type: ignore[attr-defined]
        try:
            app_launcher.open_app("trastes mágicos")
        finally:
            learning.resolve_alias = orig_resolve
            if orig_startfile is not None:
                os.startfile = orig_startfile  # type: ignore[attr-defined]
        # "calculadora" está en BUILTINS -> calc:
        self.assertEqual(opened, ["calc:"])


if __name__ == "__main__":
    unittest.main()
