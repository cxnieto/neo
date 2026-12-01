import os
import sys
import unittest
from unittest.mock import MagicMock, patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from neo import config, proactive


class TestMonitorCooldown(unittest.TestCase):
    def test_respeta_cooldown(self) -> None:
        calls = {"n": 0}

        def check():
            calls["n"] += 1
            return ["aviso"]

        mon = proactive.Monitor("x", check, cooldown=100.0)
        self.assertEqual(mon.poll(now=0.0), ["aviso"])      # primer disparo
        self.assertEqual(mon.poll(now=50.0), [])            # dentro de cooldown
        self.assertEqual(mon.poll(now=150.0), ["aviso"])    # pasado el cooldown

    def test_check_que_falla_no_propaga(self) -> None:
        mon = proactive.Monitor("boom", lambda: 1 / 0, cooldown=0.0)
        self.assertEqual(mon.poll(now=0.0), [])


class TestBatteryCheck(unittest.TestCase):
    def setUp(self) -> None:
        config.PROACTIVE_ENABLED = True
        config.BATTERY_WARN_PERCENT = 20

    def _fake_battery(self, percent, plugged):
        bat = MagicMock()
        bat.percent = percent
        bat.power_plugged = plugged
        fake_psutil = MagicMock()
        fake_psutil.sensors_battery.return_value = bat
        return patch.dict("sys.modules", {"psutil": fake_psutil})

    def test_avisa_bateria_baja_desconectada(self) -> None:
        with self._fake_battery(15, False):
            msgs = proactive._battery_check()
        self.assertTrue(msgs and "batería" in msgs[0])

    def test_no_avisa_si_esta_cargando(self) -> None:
        with self._fake_battery(10, True):
            self.assertEqual(proactive._battery_check(), [])

    def test_no_avisa_con_carga_alta(self) -> None:
        with self._fake_battery(80, False):
            self.assertEqual(proactive._battery_check(), [])


if __name__ == "__main__":
    unittest.main()
