from types import SimpleNamespace
from unittest.mock import patch

import pytest

from neo.brain import intents, router
from neo.brain.intents import parse
from neo.system import pc_control


class Fake:
    def __init__(self, intent, sure=True):
        self.said = SimpleNamespace(intent=intent, confidence=0.9, to_llm=not sure)

    def route(self, _text):
        return self.said


def decide(text, intent, sure=True):
    return router.IntentRouter(Fake(intent, sure)).decide(text, parse(text))[0]


def test_it_fixes_what_the_rules_miss():
    command = decide("que suene más fuerte", "volume_up")
    with patch.object(pc_control, "set_volume") as volume:
        command.run()
    volume.assert_called_once_with("subir")


def test_when_a_datum_is_missing_the_model_answers():
    assert decide("arranca eso que uso para programar", "close_app") is None
    assert decide("ponle volumen", "volume_set") is None


def test_not_sure_leaves_it_to_the_rules_and_then_the_model():
    assert router.label(decide("sube el volumen", "volume_down", sure=False)) == "volume_up"
    assert decide("cuéntame algo", "volume_up", sure=False) is None


def test_the_router_never_turns_a_question_or_another_order_into_a_risky_action():
    assert decide("cómo se reinicia un iphone", "restart") is None
    assert router.label(decide("apaga la música", "power_off")) == "media_pause"


def test_memory_stays_with_the_rules():
    assert router.label(decide("olvida lo de mi perro", "other")) == "internal"


@pytest.mark.parametrize("intent", sorted(router.FIXED))
def test_labels_go_and_come_back(intent):
    assert router.label(router.build(intent, "", None)) == intent


def test_the_phrases_only_use_known_labels():
    known = set(router.FIXED) | {"open_app", "close_app", "open_url", "web_search", "search_files", "weather",
                                 "volume_set", "look_screen", "time", "date", "remember", "reminder", "type_text",
                                 "other"}
    assert {r["intent"] for r in router.phrases()} == known


def test_el_ci_falla_si_las_reglas_empeoran():
    import runpy
    import sys
    from pathlib import Path

    script = str(Path(__file__).parent.parent / "evals" / "routing.py")
    real = intents.parse
    codes = []
    for decider in (real, lambda text: None if len(text) % 2 else real(text)):
        with patch.object(intents, "parse", decider), patch.object(sys, "argv", [script]):
            try:
                runpy.run_path(script, run_name="__main__")
            except SystemExit as end:
                codes.append(end.code)
    assert codes == [0, 1]
