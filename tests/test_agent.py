import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from neo import safety
from neo.brain import agent
from neo.system import pc_control
from neo.text import join_es


class FakeBrain:
    def __init__(self, ret):
        self._ret = ret

    def propose_raw(self, text, hints=""):
        return self._ret


class TestJoinEs(unittest.TestCase):
    def test_uno(self):
        self.assertEqual(join_es(["abrir Spotify"]), "abrir Spotify")

    def test_dos(self):
        self.assertEqual(join_es(["a", "b"]), "a y b")

    def test_tres(self):
        self.assertEqual(join_es(["a", "b", "c"]), "a, b y c")


class TestLooksCompound(unittest.TestCase):
    def test_simple_no(self):
        self.assertFalse(agent.looks_compound("sube el volumen"))
        self.assertFalse(agent.looks_compound("abre Spotify"))

    def test_compuesto_si(self):
        self.assertTrue(agent.looks_compound("abre Spotify y baja el volumen"))
        self.assertTrue(agent.looks_compound("abre el navegador, pon música"))
        self.assertTrue(agent.looks_compound("abre Steam luego abre Discord"))


class TestPlan(unittest.TestCase):
    def test_summary(self):
        plan = agent.Plan([
            agent.Step("open_app", {"name": "Spotify"}),
            agent.Step("set_volume_percent", {"percent": 50}),
        ])
        s = plan.summary()
        self.assertIn("abrir Spotify", s)
        self.assertIn("poner el volumen al 50 por ciento", s)
        self.assertIn("¿Lo hago, Mr. C?", s)
        self.assertIn(" y ", s)

    def test_summary_vacio(self):
        self.assertEqual(agent.Plan([]).summary(), "")

    def test_execute_orden_y_agregado(self):
        llamadas = []
        orig_open = pc_control.open_app
        orig_vol = pc_control.set_volume_percent
        pc_control.open_app = lambda name: llamadas.append(("open", name)) or "ok"
        pc_control.set_volume_percent = lambda percent: llamadas.append(("vol", percent)) or "ok"
        try:
            plan = agent.Plan([
                agent.Step("open_app", {"name": "Spotify"}),
                agent.Step("set_volume_percent", {"percent": 50}),
            ])
            out = plan.execute()
        finally:
            pc_control.open_app = orig_open
            pc_control.set_volume_percent = orig_vol
        self.assertEqual(llamadas, [("open", "Spotify"), ("vol", 50)])
        self.assertTrue(out.startswith("Listo:"))
        self.assertIn("abrir Spotify", out)

    def test_execute_un_paso_falla_sigue(self):
        orig_open = pc_control.open_app
        orig_media = pc_control.media_control

        def boom(name):
            raise RuntimeError("no existe")

        pc_control.open_app = boom
        pc_control.media_control = lambda action: "ok"
        try:
            plan = agent.Plan([
                agent.Step("open_app", {"name": "Inventada"}),
                agent.Step("media_control", {"action": "play"}),
            ])
            out = plan.execute()
        finally:
            pc_control.open_app = orig_open
            pc_control.media_control = orig_media
        self.assertIn("no pude", out)
        self.assertIn("poner música", out)  # el segundo paso sí se ejecutó


class TestPropose(unittest.TestCase):
    def test_charla_sin_acciones(self):
        res = agent.propose(FakeBrain(("Hola, Mr. C.", [])), "hola")
        self.assertIsNone(res.plan)
        self.assertEqual(res.speech, "Hola, Mr. C.")

    def test_arma_plan(self):
        calls = [
            {"name": "open_app", "args": {"name": "spotify"}},
            {"name": "media_control", "args": {"action": "play"}},
        ]
        res = agent.propose(FakeBrain(("", calls)), "ponme música")
        self.assertIsNotNone(res.plan)
        self.assertEqual(len(res.plan.steps), 2)

    def test_descarta_accion_desconocida(self):
        calls = [{"name": "hackear_nasa", "args": {}}]
        res = agent.propose(FakeBrain(("", calls)), "x")
        self.assertIsNone(res.plan)  # plan vacío -> charla

    def test_cerebro_explota(self):
        class Boom:
            def propose_raw(self, text, hints=""):
                raise RuntimeError("ollama caído")

        res = agent.propose(Boom(), "x")
        self.assertIsNone(res.plan)
        self.assertIn("No pude procesar", res.speech)


class TestPlanTier(unittest.TestCase):
    def test_low(self):
        plan = agent.Plan([agent.Step("open_app", {"name": "x"})])
        self.assertEqual(plan.tier(), safety.LOW)

    def test_hereda_high(self):
        plan = agent.Plan([
            agent.Step("open_app", {"name": "x"}),
            agent.Step("shutdown_pc", {}),
        ])
        self.assertEqual(plan.tier(), safety.HIGH)

    def test_summary_high_pide_confirmo(self):
        plan = agent.Plan([agent.Step("shutdown_pc", {})])
        s = plan.summary()
        self.assertIn("confirmo", s.lower())

    def test_summary_low_normal(self):
        plan = agent.Plan([agent.Step("open_app", {"name": "Spotify"})])
        s = plan.summary()
        self.assertIn("¿Lo hago", s)
        self.assertNotIn("confirmo", s.lower())


if __name__ == "__main__":
    unittest.main()
