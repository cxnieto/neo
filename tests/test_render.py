import os
import sys
import unittest

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from neo.audio import levels
from neo.ui import theme
from neo.ui.orb import appearance
from neo.ui.render import OrbRenderer, brand_mark


class TestOrbRenderer(unittest.TestCase):
    def setUp(self) -> None:
        self.r = OrbRenderer(96)

    def frame(self, state: str, t: float = 0.5, level: float = 0.0):
        a = appearance(state, t)
        return self.r.frame(state, t, a.core, level, arc=a.arc,
                            arc_extent=a.arc_extent, rings=a.rings)

    def test_todos_los_estados_renderizan(self) -> None:
        for state in theme.STATE_COLORS:
            img = self.frame(state)
            self.assertEqual(img.size, (96, 96))
            self.assertEqual(img.mode, "RGB")

    def test_esquinas_son_el_fondo(self) -> None:
        # Sin bordes cuadrados: el halo se apaga antes del borde del lienzo.
        px = np.asarray(self.frame("speaking", level=1.0))[0, 0]
        self.assertTrue(np.allclose(px, theme.hex_rgb(theme.BG), atol=6))

    def test_estados_se_distinguen(self) -> None:
        a = np.asarray(self.frame("listening"), dtype=int)
        b = np.asarray(self.frame("error"), dtype=int)
        self.assertGreater(np.abs(a - b).mean(), 3)

    def test_nivel_de_audio_agranda_el_nucleo(self) -> None:
        quiet = np.asarray(self.frame("speaking", level=0.0), dtype=int).sum()
        loud = np.asarray(self.frame("speaking", level=1.0), dtype=int).sum()
        self.assertGreater(loud, quiet)

    def test_marca_tiene_transparencia(self) -> None:
        mark = brand_mark(32)
        self.assertEqual((mark.size, mark.mode), ((32, 32), "RGBA"))
        alpha = np.asarray(mark)[..., 3]
        self.assertEqual(alpha[0, 0], 0)
        self.assertEqual(alpha[16, 16], 255)


class TestLevels(unittest.TestCase):
    def test_silencio_y_pico(self) -> None:
        self.assertEqual(levels.rms_level(np.zeros(320, dtype=np.int16)), 0.0)
        loud = (np.sin(np.linspace(0, 60, 320)) * 30000).astype(np.int16)
        self.assertGreater(levels.rms_level(loud), 0.9)

    def test_nivel_caduca(self) -> None:
        levels.set_mic(np.full(320, 20000, dtype=np.int16))
        self.assertGreater(levels.current(), 0.5)
        self.assertEqual(levels.current(max_age=0.0), 0.0)


if __name__ == "__main__":
    unittest.main()
