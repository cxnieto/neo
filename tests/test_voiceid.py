import os
import sys
import unittest
from unittest.mock import patch

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from neo import config
from neo.audio import voiceid, voiceprint


class TestScore(unittest.TestCase):
    """score() es coseno normalizado; se mockea el embedding."""

    def test_voces_identicas_score_alto(self) -> None:
        v = np.array([1.0, 2.0, 3.0], dtype=np.float32)
        with patch.object(voiceid, "_profile", return_value=v / np.linalg.norm(v)), \
             patch.object(voiceid, "_embed", return_value=v):
            self.assertAlmostEqual(voiceid.score(np.zeros(8)), 1.0, places=5)

    def test_voces_ortogonales_score_bajo(self) -> None:
        prof = np.array([1.0, 0.0], dtype=np.float32)
        other = np.array([0.0, 1.0], dtype=np.float32)
        with patch.object(voiceid, "_profile", return_value=prof), \
             patch.object(voiceid, "_embed", return_value=other):
            self.assertAlmostEqual(voiceid.score(np.zeros(8)), 0.0, places=5)

    def test_sin_perfil_score_none(self) -> None:
        with patch.object(voiceid, "_profile", return_value=None):
            self.assertIsNone(voiceid.score(np.zeros(8)))


class TestIsOwner(unittest.TestCase):
    def setUp(self) -> None:
        config.VOICEID_ENABLED = True
        config.VOICEID_THRESHOLD = 0.72
        patcher = patch.object(voiceid, "has_profile", return_value=True)
        self.has_profile = patcher.start()
        self.addCleanup(patcher.stop)

    def test_desactivado_siempre_owner(self) -> None:
        config.VOICEID_ENABLED = False
        self.assertTrue(voiceid.is_owner(np.zeros(8)))
        config.VOICEID_ENABLED = True

    def test_score_sobre_umbral_es_owner(self) -> None:
        with patch.object(voiceid, "score", return_value=0.85):
            self.assertTrue(voiceid.is_owner(np.zeros(8)))

    def test_score_bajo_umbral_no_es_owner(self) -> None:
        with patch.object(voiceid, "score", return_value=0.5):
            self.assertFalse(voiceid.is_owner(np.zeros(8)))

    def test_sin_perfil_respeta_fail_open(self) -> None:
        self.has_profile.return_value = False
        with patch.object(voiceid, "score", return_value=None):
            config.VOICEID_FAIL_OPEN = True
            self.assertTrue(voiceid.is_owner(np.zeros(8)))
            config.VOICEID_FAIL_OPEN = False
            self.assertFalse(voiceid.is_owner(np.zeros(8)))
            config.VOICEID_FAIL_OPEN = True

    def test_un_error_con_perfil_no_autoriza(self) -> None:
        with patch.object(voiceid, "score", return_value=None):
            self.assertTrue(config.VOICEID_FAIL_OPEN)
            self.assertFalse(voiceid.is_owner(np.zeros(8)))


class TestVoiceprint(unittest.TestCase):
    """Que coincide con resemblyzer lo comprueba tools/convert_voiceprint.py."""

    @staticmethod
    def voice(pitch: float, seconds: float = 2.0) -> np.ndarray:
        t = np.arange(int(16000 * seconds)) / 16000
        wave = sum(np.sin(2 * np.pi * pitch * k * t) / k for k in range(1, 20))
        return (0.1 * wave * (1 + 0.5 * np.sin(2 * np.pi * 4 * t))).astype(np.float32)

    def test_huella_normalizada_y_estable(self) -> None:
        a, b = voiceprint.embed(self.voice(120)), voiceprint.embed(self.voice(120, 3))
        self.assertAlmostEqual(float(np.linalg.norm(a)), 1, places=5)
        self.assertGreater(float(a @ b), 0.9)

    def test_el_silencio_no_tiene_huella(self) -> None:
        self.assertIsNone(voiceprint.embed(np.zeros(16000, np.float32)))


if __name__ == "__main__":
    unittest.main()
