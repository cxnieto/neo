import os
import sys
import unittest
from unittest.mock import patch

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from neo import config
from neo.audio import voiceid


class TestScore(unittest.TestCase):
    """score() es coseno normalizado; no carga torch (se mockea el embedding)."""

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
        with patch.object(voiceid, "score", return_value=None):
            config.VOICEID_FAIL_OPEN = True
            self.assertTrue(voiceid.is_owner(np.zeros(8)))
            config.VOICEID_FAIL_OPEN = False
            self.assertFalse(voiceid.is_owner(np.zeros(8)))
            config.VOICEID_FAIL_OPEN = True


if __name__ == "__main__":
    unittest.main()
