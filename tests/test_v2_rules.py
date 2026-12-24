"""Frases que NEO 1.2 entendía mal. Cada una falló de verdad antes de arreglarse."""
import pytest

from neo import safety
from neo.brain import agent
from neo.brain.intents import parse


@pytest.mark.parametrize("text", ["no confirmo", "claro que no", "no, eso no", "no lo hazlo", "no procede"])
@pytest.mark.parametrize("tier", [safety.CONFIRM, safety.HIGH])
def test_a_negation_never_confirms(text, tier):
    assert not safety.affirm_ok(text, tier)
    assert safety.is_negate(text)


@pytest.mark.parametrize(("text", "panic"), [
    ("pon la música más alto", False), ("sube más alto el volumen", False), ("alto", True),
    ("Neo, ¡alto!", True), ("alto, por favor", True), ("detente", True), ("Neo cancela todo", True)])
def test_only_a_bare_stop_is_panic(text, panic):
    assert safety.is_panic(text) is panic


@pytest.mark.parametrize(("text", "action", "args"), [
    ("apaga la música", "media_control", {"action": "pausa"}),
    ("quita la música", "media_control", {"action": "pausa"}),
    ("despausa", "media_control", {"action": "play"}),
    ("apágale el sonido a esto", "set_volume", {"direction": "silenciar"}),
    ("sube el volumen, por favor", "set_volume", {"direction": "subir"}),
    ("oye, apaga la computadora", "shutdown_pc", {}),
    ("apaga", "shutdown_pc", {}),
    ("reinicia la pc", "restart_pc", {}),
    ("escribe muchas gracias", "type_text", {"text": "muchas gracias"}),
])
def test_orders(text, action, args):
    assert not agent.looks_compound(text)
    command = parse(text)
    assert (command.action, command.args) == (action, args)


@pytest.mark.parametrize("text", [
    "cómo se apaga un incendio de aceite", "cómo se reinicia un iphone", "cuál es el sonido más fuerte registrado",
    "explícame qué es una pausa activa", "qué es una captura en programación", "apaga la luz"])
def test_questions_are_not_orders(text):
    assert parse(text) is None


def test_two_orders_still_go_to_the_model():
    assert agent.looks_compound("abre spotify y baja el volumen")
    assert agent.looks_compound("abre spotify, baja el volumen, por favor")


@pytest.mark.parametrize(("said", "action", "args"), [
    ("Muestra el escritorio.", "show_desktop", {}),
    ("Cierra el bloc de notas.", "close_app", {"name": "bloc notas"}),
    ("Pon el volumen al treinta.", "set_volume_percent", {"percent": 30}),
    ("Pon el volumen al treinta y cinco", "set_volume_percent", {"percent": 35}),
    ("Pon la música más alto", "set_volume", {"direction": "subir"}),
    ("Quita el sonido", "set_volume", {"direction": "silenciar"}),
    ("Abre youtube punto com", "open_url", {"url": "youtube.com"}),
    ("Pon Spotify", "open_app", {"name": "spotify"}),
])
def test_como_lo_escribe_whisper(said, action, args):
    command = parse(said)
    assert (command.action, command.args) == (action, args)


def test_recordatorio_con_el_numero_en_palabras():
    from neo.memory.reminders import parse_delay

    assert parse_delay("recuérdame en diez minutos sacar la comida") == (600.0, "sacar la comida")
