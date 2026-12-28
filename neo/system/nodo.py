"""Nodo, el launcher de juegos y apps de Mr. C, por MCP.

Nodo deja en su carpeta un ``connect.json`` con el comando de su servidor MCP y los nombres
que conoce. Aquí se abre ese servidor, se le hace una pregunta y se cierra. Instalar siempre
lo acepta una persona en la ventana de Nodo: ni NEO ni un modelo pueden aceptar por ella.
"""
from __future__ import annotations

import json
import os
import subprocess
from difflib import get_close_matches
from pathlib import Path
from typing import Any

from neo.text import normalize

CONNECT = Path(os.environ.get("APPDATA", "")) / "nodo" / "connect.json"

_SAY = {
    "opening": "Abriendo {}.",
    "already_open": "{} ya está abierto.",
    "not_installed": "{} no está instalado. Di: instala {}.",
    "failed": "{} no abrió. Prueba a instalarlo de nuevo.",
    "installing": "Instalando {}.",
    "already_installed": "{} ya está instalado.",
    "refused": "No instalé {}.",
    "updating": "Actualizando {}.",
    "up_to_date": "Todo está al día.",
    "closed": "Nodo no abrió.",
}


def _config() -> dict[str, Any] | None:
    try:
        return json.loads(CONNECT.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def match(said: str) -> str | None:
    """El juego o la app de Nodo que se parece a lo que se oyó, o None si no es de Nodo."""
    config = _config()
    key = normalize(said).replace(" ", "")
    if not config or len(key) < 3:
        return None
    names = {normalize(name).replace(" ", ""): name for name in config["names"]}
    close = get_close_matches(key, names, n=1, cutoff=0.75)
    return names[close[0]] if close else None


def call(tool: str, args: dict[str, Any] | None = None, timeout: float = 90) -> str:
    config = _config()
    if not config:
        return "No encontré Nodo en esta PC. Ábrelo una vez y prueba de nuevo."
    messages = [
        {"id": 1, "method": "initialize",
         "params": {"protocolVersion": "2025-06-18", "capabilities": {},
                    "clientInfo": {"name": "neo", "version": "2"}}},
        {"method": "notifications/initialized"},
        {"id": 2, "method": "tools/call", "params": {"name": tool, "arguments": args or {}}},
    ]
    try:
        server = subprocess.Popen(
            [config["command"], *config["args"]], env={**os.environ, **config["env"]}, text=True, encoding="utf-8",
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except OSError:
        return "No pude abrir Nodo."
    try:
        for message in messages:
            server.stdin.write(json.dumps({"jsonrpc": "2.0", **message}) + "\n")
        server.stdin.flush()
        return _answer(server, timeout)
    finally:
        server.kill()
        server.communicate()


def _answer(server: subprocess.Popen[str], timeout: float) -> str:
    from threading import Timer

    alarm = Timer(timeout, server.kill)
    alarm.start()
    try:
        for line in server.stdout:
            message = json.loads(line)
            if message.get("id") == 2 and "result" in message:
                found = message["result"].get("structuredContent", {})
                text = _SAY.get(found.get("status", ""), "Nodo no pudo hacerlo.")
                return text.replace("{}", found.get("name", "eso"))
    except ValueError:
        pass
    finally:
        alarm.cancel()
    return "Nodo no respondió."


def open_game(name: str) -> str:
    return call("open_game", {"name": name})


def install_game(name: str) -> str:
    known = match(name)
    return call("install_game", {"name": known}) if known else f"Nodo no tiene {name}."


def update_games() -> str:
    return call("update_games")
