from __future__ import annotations

import logging
import unicodedata
from dataclasses import dataclass, field
from typing import Any, Callable

from neo.memory import learning
from neo.system import pc_control as pc
from neo import safety

log = logging.getLogger("neo.agent")


def _norm(text: str) -> str:
    text = unicodedata.normalize("NFKD", text.lower())
    text = text.encode("ascii", "ignore").decode("ascii")
    return " ".join(text.split())


# Pistas de que una frase encadena varias acciones / es un objetivo, no una orden simple.
_COMPOUND_HINTS = (" y ", " e ", " luego", " despues", " tambien", " ademas", ",")


def looks_compound(text: str) -> bool:
    t = " " + _norm(text) + " "
    return any(h in t for h in _COMPOUND_HINTS)


def _join_es(items: list[str]) -> str:
    items = [i for i in items if i]
    if not items:
        return ""
    if len(items) == 1:
        return items[0]
    return ", ".join(items[:-1]) + " y " + items[-1]


def _vol_phrase(args: dict[str, Any]) -> str:
    d = _norm(str(args.get("direction", "")))
    if d in ("subir", "up", "mas"):
        return "subir el volumen"
    if d in ("silenciar", "mute", "silencio"):
        return "silenciar el volumen"
    return "bajar el volumen"


def _media_phrase(args: dict[str, Any]) -> str:
    a = _norm(str(args.get("action", "")))
    return {
        "play": "poner música",
        "pausa": "pausar la música",
        "pause": "pausar la música",
        "siguiente": "pasar a la siguiente",
        "anterior": "volver a la anterior",
    }.get(a, "controlar la música")


# Registro de acciones: nombre -> handler que la ejecuta + frase para el resumen.
# Los nombres deben coincidir con los de tools.TOOLS.
ACTIONS: dict[str, dict[str, Callable[[dict[str, Any]], str]]] = {
    "open_app": {
        "run": lambda a: pc.open_app(str(a.get("name", ""))),
        "phrase": lambda a: f"abrir {a.get('name', 'la app')}",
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

    def tier(self) -> str:
        return safety.plan_tier([s.name for s in self.steps])

    def summary(self) -> str:
        phrases = [
            ACTIONS[s.name]["phrase"](s.args) for s in self.steps if s.name in ACTIONS
        ]
        if not phrases:
            return ""
        if self.tier() == safety.HIGH:
            return f"Voy a {_join_es(phrases)}. Di 'confirmo' para hacerlo, Mr. C."
        return f"Voy a {_join_es(phrases)}. ¿Lo hago, Mr. C?"

    def execute(self) -> str:
        done: list[str] = []
        for s in self.steps:
            spec = ACTIONS.get(s.name)
            if spec is None:
                continue
            try:
                spec["run"](s.args)
                safety.audit("EXEC", s.name, confirmed=True, outcome="ok", args=s.args)
                done.append(spec["phrase"](s.args))
            except Exception as exc:  # noqa: BLE001
                safety.audit("EXEC", s.name, confirmed=True, outcome=f"error: {exc}", args=s.args)
                done.append(f"no pude {spec['phrase'](s.args)} ({exc})")
        if not done:
            return "No había nada que hacer, Mr. C."
        return "Listo: " + _join_es(done) + "."


@dataclass
class AgentResult:
    speech: str | None = None
    plan: Plan | None = None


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
