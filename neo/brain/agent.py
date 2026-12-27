from __future__ import annotations

import logging
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from typing import Any

from neo import safety
from neo.memory import learning
from neo.system import nodo, web
from neo.system import pc_control as pc
from neo.text import join_es, normalize, strip_courtesy

log = logging.getLogger("neo.agent")


# Pistas de que una frase encadena varias acciones / es un objetivo, no una orden simple.
_COMPOUND_HINTS = (" y ", " e ", " luego", " despues", " tambien", " ademas", ",")


def looks_compound(text: str) -> bool:
    t = " " + normalize(strip_courtesy(text)) + " "
    return any(h in t for h in _COMPOUND_HINTS)


def _vol_phrase(args: dict[str, Any]) -> str:
    d = normalize(str(args.get("direction", "")))
    if d in ("subir", "up", "mas"):
        return "subir el volumen"
    if d in ("silenciar", "mute", "silencio"):
        return "silenciar el volumen"
    return "bajar el volumen"


def _media_phrase(args: dict[str, Any]) -> str:
    a = normalize(str(args.get("action", "")))
    return {
        "play": "poner música",
        "pausa": "pausar la música",
        "pause": "pausar la música",
        "siguiente": "pasar a la siguiente",
        "anterior": "volver a la anterior",
    }.get(a, "controlar la música")


# Registro de acciones: nombre -> handler que la ejecuta + frase para el resumen.
# Los nombres deben coincidir con los de tools.TOOLS.
ACTIONS: dict[str, dict[str, Any]] = {
    "open_app": {
        "run": lambda a: pc.open_app(str(a.get("name", ""))),
        "phrase": lambda a: f"abrir {a.get('name', 'la app')}",
    },
    "install_game": {
        "run": lambda a: nodo.install_game(str(a.get("name", ""))), "says": True,
        "phrase": lambda a: f"instalar {a.get('name', 'el juego')}",
    },
    "update_games": {
        "run": lambda a: nodo.update_games(), "says": True,
        "phrase": lambda a: "actualizar los juegos",
    },
    "close_app": {
        "run": lambda a: pc.close_app(str(a.get("name", ""))),
        "phrase": lambda a: f"cerrar {a.get('name', 'la app')}",
    },
    "set_volume": {
        "run": lambda a: pc.set_volume(str(a.get("direction", "")), a.get("steps")),
        "phrase": _vol_phrase,
    },
    "set_volume_percent": {
        "run": lambda a: pc.set_volume_percent(int(a.get("percent", 50))),
        "phrase": lambda a: f"poner el volumen al {int(a.get('percent', 50))} por ciento",
    },
    "media_control": {
        "run": lambda a: pc.media_control(str(a.get("action", ""))),
        "phrase": _media_phrase,
    },
    "type_text": {
        "run": lambda a: pc.type_text(str(a.get("text", ""))),
        "phrase": lambda a: f"escribir '{a.get('text', '')}'",
    },
    "take_screenshot": {
        "run": lambda a: pc.take_screenshot(),
        "phrase": lambda a: "tomar una captura",
    },
    "open_url": {
        "run": lambda a: pc.open_url(str(a.get("url", ""))),
        "phrase": lambda a: f"abrir {a.get('url', 'la página')}",
    },
    "show_desktop": {
        "run": lambda a: pc.show_desktop(),
        "phrase": lambda a: "mostrar el escritorio",
    },
    # Las que informan ("says"): su resultado es la respuesta, no un "listo".
    "search_files": {
        "run": lambda a: pc.search_files(str(a.get("query", ""))), "says": True,
        "phrase": lambda a: f"buscar el archivo {a.get('query', '')}",
    },
    "get_weather": {
        "run": lambda a: web.weather(str(a.get("city", ""))), "says": True,
        "phrase": lambda a: "consultar el clima",
    },
    "web_search": {
        "run": lambda a: web.web_search(str(a.get("query", ""))), "says": True,
        "phrase": lambda a: f"buscar en internet {a.get('query', '')}",
    },
    "lock_pc": {"run": lambda a: pc.lock_pc(), "phrase": lambda a: "bloquear la PC"},
    "sleep_pc": {"run": lambda a: pc.sleep_pc(), "phrase": lambda a: "suspender la PC"},
    "shutdown_pc": {"run": lambda a: pc.shutdown_pc(), "phrase": lambda a: "apagar la PC"},
    "restart_pc": {"run": lambda a: pc.restart_pc(), "phrase": lambda a: "reiniciar la PC"},
}


@dataclass
class Step:
    name: str
    args: dict[str, Any] = field(default_factory=dict)


@dataclass
class Plan:
    steps: list[Step]
    failed: bool = False

    def tier(self) -> str:
        return safety.plan_tier([s.name for s in self.steps])

    def only_informs(self) -> bool:
        return all(ACTIONS.get(s.name, {}).get("says") for s in self.steps)

    def summary(self) -> str:
        phrases = [
            ACTIONS[s.name]["phrase"](s.args) for s in self.steps if s.name in ACTIONS
        ]
        if not phrases:
            return ""
        if self.tier() == safety.HIGH:
            return f"Voy a {join_es(phrases)}. Di 'confirmo' para hacerlo, Mr. C."
        return f"Voy a {join_es(phrases)}. ¿Lo hago, Mr. C?"

    def execute(self) -> str:
        done: list[str] = []
        said: list[str] = []
        self.failed = False
        for s in self.steps:
            spec = ACTIONS.get(s.name)
            if spec is None:
                continue
            try:
                result = spec["run"](s.args)
                safety.audit("EXEC", s.name, confirmed=True, outcome="ok", args=s.args)
                if spec.get("says"):
                    said.append(result)
                else:
                    done.append(spec["phrase"](s.args))
            except Exception as exc:  # noqa: BLE001
                self.failed = True
                safety.audit("EXEC", s.name, confirmed=True, outcome=f"error: {exc}", args=s.args)
                done.append(f"no pude {spec['phrase'](s.args)} ({exc})")
        if done:
            said.insert(0, "Listo: " + join_es(done) + ".")
        return " ".join(said) or "No había nada que hacer, Mr. C."


@dataclass
class AgentResult:
    speech: str | None = None
    plan: Plan | None = None
    stream: Iterator[str] | None = None  # frases en streaming (solo conversación)


def _to_steps(calls: list[dict[str, Any]]) -> list[Step]:
    steps: list[Step] = []
    for call in calls:
        name = call.get("name")
        if name in ACTIONS:
            steps.append(Step(name, dict(call.get("args") or {})))
    return steps


def propose(brain: Any, text: str) -> AgentResult:
    """Pide al cerebro una ronda en modo agente y arma un plan (sin ejecutar)."""
    try:
        hints = learning.hints_for(text)
        content, calls = brain.propose_raw(text, hints)
    except Exception:  # noqa: BLE001
        log.exception("Error consultando al cerebro en modo agente")
        return AgentResult(speech="No pude procesar eso, Mr. C.")

    steps = _to_steps(calls)
    if not steps:
        # Sin acciones válidas: es conversación (o el modelo no entendió).
        return AgentResult(speech=(content or "").strip() or "¿Me lo repites, Mr. C?")
    return AgentResult(speech=(content or "").strip() or None, plan=Plan(steps))


def propose_stream(brain: Any, text: str, stop: Callable[[], bool] = lambda: False) -> AgentResult:
    """Como :func:`propose`, pero la conversación llega como frases en streaming."""
    try:
        sentences, calls = brain.propose_stream(text, learning.hints_for(text), stop)
    except Exception:  # noqa: BLE001
        log.exception("Error consultando al cerebro en modo agente")
        return AgentResult(speech="No pude procesar eso, Mr. C.")
    steps = _to_steps(calls)
    if steps:
        return AgentResult(plan=Plan(steps))
    return AgentResult(stream=sentences)
