"""intent-router dentro de NEO: decide qué orden es; las reglas ponen los datos.

    python -m neo.brain.router train     aprende de neo/data/phrases.jsonl y de tus frases

``ROUTER_MODE``: ``off`` (solo reglas), ``shadow`` (actúan las reglas y se anota qué
habría hecho el router) u ``on``. Si el router no está seguro, o una pregunta o las reglas lo
contradicen en una acción de riesgo, mandan las reglas; lo que nadie reconoce va al LLM.
"""
from __future__ import annotations

import json
import logging
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from neo import config
from neo.brain import intents
from neo.brain.intents import Command
from neo.system import pc_control as pc
from neo.system import web

log = logging.getLogger("neo.router")

PHRASES = Path(__file__).resolve().parent.parent / "data" / "phrases.jsonl"

# Orden sin datos -> acción y argumentos de NEO.
FIXED: dict[str, tuple[str, dict[str, Any]]] = {
    "volume_up": ("set_volume", {"direction": "subir"}),
    "volume_down": ("set_volume", {"direction": "bajar"}),
    "mute": ("set_volume", {"direction": "silenciar"}),
    "media_next": ("media_control", {"action": "siguiente"}),
    "media_previous": ("media_control", {"action": "anterior"}),
    "media_pause": ("media_control", {"action": "pausa"}),
    "media_play": ("media_control", {"action": "play"}),
    "screenshot": ("take_screenshot", {}),
    "show_desktop": ("show_desktop", {}),
    "lock_pc": ("lock_pc", {}),
    "sleep_pc": ("sleep_pc", {}),
    "power_off": ("shutdown_pc", {}),
    "restart": ("restart_pc", {}),
}
SENSITIVE = {"lock_pc", "sleep_pc", "shutdown_pc", "restart_pc"}


@dataclass(frozen=True)
class Opinion:
    intent: str
    confidence: float
    sure: bool


def label(command: Command | None) -> str:
    """El nombre que usa intent-router para una orden de NEO ("other" = que decida el LLM)."""
    if command is None:
        return "other"
    for intent, (action, args) in FIXED.items():
        if command.action == action and all(command.args.get(k) == v for k, v in args.items()):
            return intent
    if command.action:
        return {"get_weather": "weather", "set_volume_percent": "volume_set"}.get(command.action, command.action)
    calls = {"remember": "remember", "schedule_from_voice": "reminder", "look": "look_screen",
             "_now_time": "time", "_now_date": "date"}
    used = (command.run.__name__, *command.run.__code__.co_names)
    return next((calls[name] for name in used if name in calls), "internal")


def build(intent: str, text: str, rules: Command | None) -> Command | None:
    """La orden completa, o None si falta un dato: entonces responde el LLM, no se adivina."""
    if rules is not None and label(rules) == intent:
        return rules
    if intent in FIXED:
        action, args = FIXED[intent]
        run = {"set_volume": lambda: pc.set_volume(args["direction"]),
               "media_control": lambda: pc.media_control(args["action"])}.get(action)
        return Command("confirm" if action in SENSITIVE else "do", run or getattr(pc, action),
                       action=action, args=dict(args))
    if intent == "time":
        return Command("do", intents._now_time)
    if intent == "date":
        return Command("do", intents._now_date)
    if intent == "volume_set" and (m := re.search(r"\b(\d{1,3})\b", text)):
        percent = min(100, int(m.group(1)))
        return Command("do", lambda: pc.set_volume_percent(percent), action="set_volume_percent",
                       args={"percent": percent})
    if intent == "weather":
        m = re.search(r"\ben (.+?)[ ?.!]*$", text, re.IGNORECASE)
        city = m.group(1) if m else ""
        return Command("do", lambda: web.weather(city), action="get_weather", args={"city": city})
    return None


class IntentRouter:
    def __init__(self, router: Any) -> None:
        self._router = router

    def opinion(self, text: str) -> Opinion:
        d = self._router.route(text)
        return Opinion(d.intent, round(d.confidence, 3), not d.to_llm)

    def decide(self, text: str, rules: Command | None) -> tuple[Command | None, Opinion]:
        said = self.opinion(text)
        if rules is not None and label(rules) == "internal":
            return rules, said  # memoria, alias, agenda: el router no las conoce
        doubtful = said.intent in FIXED and intents.is_question(text)  # "¿cómo se reinicia un iPhone?"
        risky = FIXED.get(said.intent, ("",))[0] in SENSITIVE and rules is not None and label(rules) != said.intent
        if not said.sure or doubtful or risky:
            return rules, said
        return build(said.intent, text, rules), said


def phrases(own: Path | None = None) -> list[dict[str, str]]:
    rows = []
    for path in (PHRASES, own or Path(config.ROUTER_PHRASES)):
        if path.exists():
            rows += [json.loads(line) for line in path.read_text("utf-8").splitlines() if line.strip()]
    return rows


def train(target: Path | None = None) -> str:
    from intent_router import Router
    from intent_router.embed import E5

    router = Router.train(phrases(), embed=E5())
    target = target or Path(config.ROUTER_MODEL)
    router.save(target)
    return (f"{len(router.labels)} intenciones, {router.cv_accuracy:.1%} en validación cruzada; "
            f"actúa con {router.threshold:.0%} de seguridad. Guardado en {target}")


def load() -> IntentRouter | None:
    """None si está apagado o sin entrenar. NEO sigue con sus reglas."""
    if config.ROUTER_MODE == "off":
        return None
    path = Path(config.ROUTER_MODEL)
    if not path.exists():
        log.warning("Router sin entrenar; sigo con reglas. Entrénalo con: python -m neo.brain.router train")
        return None
    try:
        from intent_router import Router
        from intent_router.embed import E5

        router = IntentRouter(Router.load(path, E5()))
        router.opinion("hola")  # calienta el modelo
        return router
    except Exception:  # noqa: BLE001
        log.exception("No pude cargar el router; sigo con reglas")
        return None


if __name__ == "__main__":
    if sys.argv[1:] != ["train"]:
        sys.exit(__doc__)
    print(train())
