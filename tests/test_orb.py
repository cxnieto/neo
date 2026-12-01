import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from neo.ui import theme
from neo.ui.orb import Appearance, appearance

PALETTE = set(theme.STATE_COLORS.values())
KNOWN_STATES = list(theme.STATE_COLORS.keys())


class TestAppearance(unittest.TestCase):
    def test_color_valido_y_parametros_en_rango(self):
        for state in KNOWN_STATES:
            for t in (0.0, 0.13, 0.5, 1.0, 3.7):
                a = appearance(state, t)
                self.assertIsInstance(a, Appearance)
                self.assertEqual(a.color, theme.state_color(state))
                self.assertIn(a.color, PALETTE)
                self.assertGreaterEqual(a.core, 0.0)
                self.assertLessEqual(a.core, 1.0)
                if a.arc is not None:
                    self.assertGreaterEqual(a.arc, 0.0)
                    self.assertLess(a.arc, 360.0)
                for ring in a.rings:
                    self.assertGreaterEqual(ring.radius, 0.0)
                    self.assertLessEqual(ring.radius, 1.0)
                    self.assertGreaterEqual(ring.alpha, 0.0)
                    self.assertLessEqual(ring.alpha, 1.0)

    def test_estado_desconocido_cae_a_idle(self):
        for t in (0.0, 0.5, 2.3):
            self.assertEqual(appearance("ni-idea", t), appearance("idle", t))

    def test_listening_respira_varia_con_t(self):
        # El núcleo en listening no es constante entre dos instantes distintos.
        self.assertNotAlmostEqual(
            appearance("listening", 0.0).core,
            appearance("listening", 0.4).core,
        )

    def test_transcribing_y_thinking_tienen_arco(self):
        self.assertIsNotNone(appearance("transcribing", 0.2).arc)
        self.assertIsNotNone(appearance("thinking", 0.2).arc)

    def test_speaking_emite_anillos(self):
        self.assertTrue(appearance("speaking", 0.3).rings)

    def test_idle_sin_arco_ni_anillos(self):
        a = appearance("idle", 1.0)
        self.assertIsNone(a.arc)
        self.assertEqual(a.rings, [])


if __name__ == "__main__":
    unittest.main()
