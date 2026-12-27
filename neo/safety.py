from __future__ import annotations

import logging
from collections.abc import Iterable
from logging.handlers import RotatingFileHandler
from pathlib import Path

from neo import config
from neo.text import normalize

log = logging.getLogger("neo.safety")

LOW, CONFIRM, HIGH = "LOW", "CONFIRM", "HIGH"

# Fuente única de verdad: riesgo por acción. Los nombres coinciden con
# tools.TOOLS / agent.ACTIONS / los handlers de pc_control.
_TIERS: dict[str, str] = {
    "open_app": LOW,
    "install_game": LOW,  # el permiso de verdad lo da una persona en la ventana de Nodo
    "update_games": LOW,
    "set_volume": LOW,
    "set_volume_percent": LOW,
    "media_control": LOW,
    "take_screenshot": LOW,
    "open_url": LOW,
    "show_desktop": LOW,
    "search_files": LOW,
    "get_weather": LOW,
    "web_search": LOW,
    "paste_snippet": LOW,  # el texto lo guardó Mr. C y se pega sin salto final
    "snap_window": LOW,
    "undo": LOW,
    "close_app": CONFIRM,
    "type_text": CONFIRM,
    "lock_pc": CONFIRM,
    "sleep_pc": CONFIRM,
    "shutdown_pc": HIGH,
    "restart_pc": HIGH,
}

_ORDER = {LOW: 0, CONFIRM: 1, HIGH: 2}

# Afirmaciones aceptadas para CONFIRM (casuales) y para HIGH (estrictas).
AFFIRM = {
    "si", "claro", "dale", "hazlo", "confirmo", "confirmado", "adelante",
    "ok", "okay", "correcto", "afirmativo", "procede", "hagalo", "eso",
}
AFFIRM_STRICT = {"confirmo", "confirmado", "procede", "hazlo"}
NEGATE = {"no", "cancela", "cancelar", "negativo", "detente", "para", "nada"}
# Frases de freno de pánico (normalizadas, sin acentos).
PANIC = {"detente", "para todo", "cancela todo", "silencio total"}
# "Alto" solo frena si es todo lo que dijo: "pon la música más alto" no es pánico.
PANIC_ALONE = {"alto"}


def _tokens(text: str) -> set[str]:
    return {w.strip(".,!?¿¡") for w in normalize(text).split()}


def tier(action: str) -> str:
    """Tier de riesgo de una acción. Desconocida -> CONFIRM (fail-safe)."""
    return _TIERS.get(action, CONFIRM)


def plan_tier(names: Iterable[str]) -> str:
    """Tier de un plan = el máximo de los tiers de sus pasos."""
    best = LOW
    for n in names:
        t = tier(n)
        if _ORDER[t] > _ORDER[best]:
            best = t
    return best


def needs_confirm(t: str) -> bool:
    return t != LOW


def affirm_ok(text: str, t: str) -> bool:
    """¿El texto confirma? Para HIGH exige el set estricto. Una negación gana siempre:
    "no confirmo" contiene "confirmo" y no autoriza nada."""
    allowed = AFFIRM_STRICT if t == HIGH else AFFIRM
    return bool(_tokens(text) & allowed) and not is_negate(text)


def is_negate(text: str) -> bool:
    return bool(_tokens(text) & NEGATE)


def is_panic(text: str) -> bool:
    if not config.PANIC_ENABLED:
        return False
    wake = {normalize(w) for w in config.WAKE_WORDS}
    said = _tokens(text) - wake - {"por", "favor", "ya"}
    if said and said <= PANIC_ALONE:
        return True
    padded = f" {normalize(text)} "
    return any(f" {p} " in padded for p in PANIC)


def confirm_prompt(t: str, desc: str) -> str:
    """Frase que NEO dice para pedir confirmación, según el tier."""
    if t == HIGH:
        return f"Voy a {desc}. Di 'confirmo' para hacerlo, Mr. C."
    return f"Voy a {desc}. ¿Lo hago, Mr. C?"


# ---------- auditoría ----------

_AUDIT_LOGGER: logging.Logger | None = None


def reset_audit_logger() -> None:
    """Cierra y olvida el logger de auditoría (para tests / cambio de ruta)."""
    global _AUDIT_LOGGER
    if _AUDIT_LOGGER is not None:
        for h in list(_AUDIT_LOGGER.handlers):
            h.close()
            _AUDIT_LOGGER.removeHandler(h)
    _AUDIT_LOGGER = None


def _audit_logger() -> logging.Logger:
    global _AUDIT_LOGGER
    if _AUDIT_LOGGER is not None:
        return _AUDIT_LOGGER
    lg = logging.getLogger("neo.audit.file")
    lg.setLevel(logging.INFO)
    lg.propagate = False
    path = Path(config.AUDIT_LOG)
    path.parent.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(path, maxBytes=512_000, backupCount=3, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s | %(message)s", "%Y-%m-%d %H:%M:%S"))
    lg.addHandler(handler)
    _AUDIT_LOGGER = lg
    return lg


def _redact(action: str, args: dict | None) -> dict:
    args = dict(args or {})
    if action == "type_text" and "text" in args:
        args["text"] = f"<{len(str(args['text']))} chars>"
    return args


def audit(event: str, action: str, t: str | None = None, *,
          confirmed: bool | None = None, outcome: str = "", args: dict | None = None) -> None:
    """Escribe una línea de auditoría. Nunca rompe la acción si falla."""
    if not config.SECURITY_AUDIT:
        return
    try:
        t = t or tier(action)
        conf = "" if confirmed is None else f" | confirmed={'yes' if confirmed else 'no'}"
        line = f"{event} | {action} | {t}{conf} | {outcome} | {_redact(action, args)}"
        _audit_logger().info(line)
    except Exception:  # noqa: BLE001
        log.exception("Error escribiendo auditoría")
