import time
import unittest

import numpy as np

from neo import config
from neo.audio.listener import Listener, Utterance


class ScriptedVad:
    """Voz donde diga el guion: True = habla. 1 paso = un frame de 30 ms."""

    def __init__(self, script):
        self.script = iter(script)

    def is_speech(self, *_args):
        return next(self.script)


def run(script, on=lambda u: None):
    got: list[Utterance] = []

    def deliver(u):
        got.append(u)
        on(u)

    listener = Listener(deliver)
    listener.vad = ScriptedVad(script)
    frame = np.zeros(listener.frame_len, np.int16)
    for _ in script:
        listener.feed(frame)
    return got


EARLY = config.EARLY_SILENCE_MS // config.FRAME_MS
FULL = config.SILENCE_MS // config.FRAME_MS


class TestListener(unittest.TestCase):
    def test_entrega_pronto_y_cierra_despues(self) -> None:
        got = run([True] * 50 + [False] * EARLY)
        self.assertEqual(len(got), 1)
        self.assertEqual(got[0]._state, "open")
        got = run([True] * 50 + [False] * FULL)
        self.assertEqual((len(got), got[0]._state), (1, "closed"))

    def test_una_pausa_corta_cancela_y_vuelve_con_todo(self) -> None:
        got = run([True] * 50 + [False] * EARLY + [True] * 30 + [False] * FULL)
        self.assertEqual([u._state for u in got], ["cancelled", "closed"])
        self.assertGreater(got[1].audio.size, got[0].audio.size)

    def test_tras_actuar_lo_siguiente_es_otra_frase(self) -> None:
        got = run([True] * 50 + [False] * EARLY + [True] * 30 + [False] * FULL, on=lambda u: u.claim())
        self.assertEqual([u._state for u in got], ["claimed", "claimed"])
        self.assertLess(got[1].audio.size, got[0].audio.size)

    def test_el_final_es_el_de_la_voz(self) -> None:
        before = time.perf_counter()
        got = run([True] * 50 + [False] * EARLY)
        self.assertLess(got[0].ended_at, before - 0.2)  # el silencio ya transcurrido se descuenta

    def test_ruido_corto_no_es_un_turno(self) -> None:
        self.assertEqual(run([True] * 2 + [False] * FULL), [])

    def test_pausar_libera_a_quien_espera(self) -> None:
        got: list[Utterance] = []
        listener = Listener(got.append)
        listener.vad = ScriptedVad([True] * 50 + [False] * EARLY)
        for _ in range(50 + EARLY):
            listener.feed(np.zeros(listener.frame_len, np.int16))
        listener.pause()
        self.assertTrue(got[0].wait(0.1))
