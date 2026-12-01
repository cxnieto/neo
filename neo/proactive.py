from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from datetime import datetime

from neo import config
from neo.memory import reminders

log = logging.getLogger("neo.proactive")


class Monitor:
    """Una fuente de eventos proactivos con su propio cooldown.

    ``check`` devuelve un mensaje hablable (o lista de ellos) cuando hay algo
    que decir, o None/[]. El motor respeta ``cooldown`` segundos entre avisos
    del mismo monitor para no volverse repetitivo.
    """

    def __init__(self, name: str, check: Callable[[], list[str]], cooldown: float) -> None:
        self.name = name
        self.check = check
        self.cooldown = cooldown
        self._last = float("-inf")  # nunca disparó: el primer poll siempre evalúa

    def poll(self, now: float) -> list[str]:
        if now - self._last < self.cooldown:
            return []
        try:
            msgs = self.check() or []
        except Exception:  # noqa: BLE001
            log.exception("Monitor proactivo '%s' falló", self.name)
            return []
        if msgs:
            self._last = now
        return msgs


# ---------- chequeos concretos (locales) ----------

def _battery_check() -> list[str]:
    if not config.PROACTIVE_ENABLED:
        return []
    try:
        import psutil

        bat = psutil.sensors_battery()
    except Exception:  # noqa: BLE001
        return []
    if bat is None or bat.power_plugged:
        return []
    if bat.percent <= config.BATTERY_WARN_PERCENT:
        return [f"Mr. C, la batería está al {round(bat.percent)} por ciento. Conviene conectar el cargador."]
    return []


def _reminders_check() -> list[str]:
    return reminders.due_messages()


_greeting_done = False


def _greeting_check() -> list[str]:
    """Saluda una sola vez según la hora (si está habilitado)."""
    global _greeting_done
    if not config.GREETING_ENABLED or _greeting_done:
        return []
    _greeting_done = True
    h = datetime.now().hour
    if h < 12:
        saludo = "Buenos días, Mr. C. Aquí estoy."
    elif h < 19:
        saludo = "Buenas tardes, Mr. C. A la orden."
    else:
        saludo = "Buenas noches, Mr. C. Aquí estoy."
    return [saludo]


def default_monitors() -> list[Monitor]:
    mons = [
        Monitor("battery", _battery_check, config.BATTERY_COOLDOWN),
        Monitor("reminders", _reminders_check, 0.0),
    ]
    if config.GREETING_ENABLED:
        mons.append(Monitor("greeting", _greeting_check, 1e9))
    return mons


class Proactive:
    """Hilo daemon que sondea monitores y entrega mensajes por un callback."""

    def __init__(self, announce: Callable[[str], None],
                 monitors: list[Monitor] | None = None) -> None:
        self.announce = announce
        self.monitors = monitors if monitors is not None else default_monitors()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if not config.PROACTIVE_ENABLED:
            return
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def _run(self) -> None:
        # Pequeña espera inicial para no hablar encima del arranque.
        self._stop.wait(5)
        while not self._stop.is_set():
            now = time.monotonic()
            for mon in list(self.monitors):  # el Assistant puede añadir/quitar monitores
                for msg in mon.poll(now):
                    try:
                        self.announce(msg)
                    except Exception:  # noqa: BLE001
                        log.exception("Error anunciando un evento proactivo")
            self._stop.wait(config.PROACTIVE_INTERVAL)
