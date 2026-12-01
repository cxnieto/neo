import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from neo import config, safety


class TestTier(unittest.TestCase):
    def test_low(self):
        for a in ("open_app", "set_volume", "set_volume_percent",
                  "media_control", "take_screenshot"):
            self.assertEqual(safety.tier(a), safety.LOW, a)

    def test_confirm(self):
        for a in ("close_app", "type_text", "lock_pc", "sleep_pc"):
            self.assertEqual(safety.tier(a), safety.CONFIRM, a)

    def test_high(self):
        for a in ("shutdown_pc", "restart_pc"):
            self.assertEqual(safety.tier(a), safety.HIGH, a)

    def test_desconocido_es_confirm(self):
        self.assertEqual(safety.tier("hackear_nasa"), safety.CONFIRM)
        self.assertEqual(safety.tier(""), safety.CONFIRM)


class TestPlanTier(unittest.TestCase):
    def test_maximo(self):
        self.assertEqual(safety.plan_tier(["open_app", "set_volume"]), safety.LOW)
        self.assertEqual(safety.plan_tier(["open_app", "close_app"]), safety.CONFIRM)
        self.assertEqual(safety.plan_tier(["open_app", "shutdown_pc"]), safety.HIGH)

    def test_vacio_es_low(self):
        self.assertEqual(safety.plan_tier([]), safety.LOW)


class TestNeedsConfirm(unittest.TestCase):
    def test_low_no(self):
        self.assertFalse(safety.needs_confirm(safety.LOW))

    def test_confirm_high_si(self):
        self.assertTrue(safety.needs_confirm(safety.CONFIRM))
        self.assertTrue(safety.needs_confirm(safety.HIGH))


class TestAffirmOk(unittest.TestCase):
    def test_confirm_acepta_casual(self):
        self.assertTrue(safety.affirm_ok("sí", safety.CONFIRM))
        self.assertTrue(safety.affirm_ok("ok dale", safety.CONFIRM))
        self.assertTrue(safety.affirm_ok("confirmo", safety.CONFIRM))

    def test_high_rechaza_casual(self):
        for w in ("sí", "ok", "claro", "dale", "eso", "okay"):
            self.assertFalse(safety.affirm_ok(w, safety.HIGH), w)

    def test_high_acepta_estricto(self):
        for w in ("confirmo", "confirmado", "procede", "hazlo"):
            self.assertTrue(safety.affirm_ok(w, safety.HIGH), w)

    def test_negate(self):
        self.assertTrue(safety.is_negate("no"))
        self.assertTrue(safety.is_negate("cancela"))
        self.assertFalse(safety.is_negate("confirmo"))


class TestPanic(unittest.TestCase):
    def test_frases(self):
        for p in ("detente", "para todo", "cancela todo", "alto", "silencio total"):
            self.assertTrue(safety.is_panic(p), p)

    def test_dentro_de_frase(self):
        self.assertTrue(safety.is_panic("neo detente por favor"))

    def test_texto_normal_no(self):
        self.assertFalse(safety.is_panic("abre spotify"))
        self.assertFalse(safety.is_panic("sube el volumen"))


class TestConfirmPrompt(unittest.TestCase):
    def test_confirm(self):
        s = safety.confirm_prompt(safety.CONFIRM, "cerrar Spotify")
        self.assertIn("cerrar Spotify", s)
        self.assertIn("¿Lo hago", s)

    def test_high_pide_confirmo(self):
        s = safety.confirm_prompt(safety.HIGH, "apagar la PC")
        self.assertIn("apagar la PC", s)
        self.assertIn("confirmo", s.lower())


class TestAudit(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.NamedTemporaryFile(suffix=".log", delete=False)
        self.tmp.close()
        self._orig_log = config.AUDIT_LOG
        self._orig_on = config.SECURITY_AUDIT
        config.AUDIT_LOG = self.tmp.name
        config.SECURITY_AUDIT = True
        safety.reset_audit_logger()

    def tearDown(self):
        config.AUDIT_LOG = self._orig_log
        config.SECURITY_AUDIT = self._orig_on
        safety.reset_audit_logger()
        os.unlink(self.tmp.name)

    def _read(self):
        with open(self.tmp.name, encoding="utf-8") as f:
            return f.read()

    def test_escribe_linea(self):
        safety.audit("EXEC", "open_app", safety.LOW,
                     confirmed=False, outcome="ok", args={"name": "Spotify"})
        contenido = self._read()
        self.assertIn("EXEC", contenido)
        self.assertIn("open_app", contenido)
        self.assertIn("Spotify", contenido)

    def test_redacta_type_text(self):
        safety.audit("EXEC", "type_text", safety.CONFIRM,
                     confirmed=True, outcome="ok", args={"text": "mi contraseña secreta"})
        contenido = self._read()
        self.assertNotIn("contraseña", contenido)
        self.assertNotIn("secreta", contenido)
        self.assertIn("chars>", contenido)

    def test_desactivado_no_escribe(self):
        config.SECURITY_AUDIT = False
        safety.reset_audit_logger()
        safety.audit("EXEC", "open_app", safety.LOW, args={"name": "x"})
        self.assertEqual(self._read(), "")


if __name__ == "__main__":
    unittest.main()
