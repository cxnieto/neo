from __future__ import annotations

import os
import subprocess
from functools import lru_cache
from pathlib import Path

from neo.memory import learning
from neo.system import nodo
from neo.text import normalize

# Apps de sistema / UWP que no aparecen como .lnk en el menú Inicio.
BUILTINS: dict[str, str] = {
    "calculadora": "calc:",
    "calculator": "calc:",
    "bloc de notas": "notepad",
    "notepad": "notepad",
    "explorador": "explorer",
    "explorador de archivos": "explorer",
    "configuracion": "ms-settings:",
    "ajustes": "ms-settings:",
    "terminal": "wt",
    "cmd": "cmd",
    "powershell": "powershell",
    "paint": "mspaint",
    "camara": "microsoft.windows.camera:",
    "fotos": "ms-photos:",
}

# Protocolos conocidos para apps que registran URI.
PROTOCOLS: dict[str, str] = {
    "steam": "steam://open/main",
    "spotify": "spotify:",
    "epic": "com.epicgames.launcher:",
    "epic games": "com.epicgames.launcher:",
}

_START_MENU_DIRS = [
    Path(os.environ.get("APPDATA", "")) / "Microsoft/Windows/Start Menu/Programs",
    Path(os.environ.get("PROGRAMDATA", "")) / "Microsoft/Windows/Start Menu/Programs",
]


@lru_cache(maxsize=1)
def _index() -> dict[str, Path]:
    """Mapa { nombre normalizado del acceso directo : ruta .lnk }."""
    index: dict[str, Path] = {}
    for base in _START_MENU_DIRS:
        if not base.exists():
            continue
        for lnk in base.rglob("*.lnk"):
            name = normalize(lnk.stem)
            if name and name not in index:
                index[name] = lnk
    return index


def _best_match(query: str) -> Path | None:
    q = normalize(query)
    if not q:
        return None
    index = _index()
    if q in index:
        return index[q]
    # empieza por la consulta
    for name, path in index.items():
        if name.startswith(q):
            return path
    # contiene la consulta
    for name, path in index.items():
        if q in name:
            return path
    # solapamiento de palabras
    q_words = set(q.split())
    best: tuple[int, Path] | None = None
    for name, path in index.items():
        score = len(q_words & set(name.split()))
        if score and (best is None or score > best[0]):
            best = (score, path)
    return best[1] if best else None


def open_app(name: str) -> str:
    # Alias aprendido ("el navegador" -> "Brave"): tiene prioridad sobre la búsqueda.
    alias = learning.resolve_alias(name)
    if alias:
        name = alias
    key = normalize(name)

    if key in BUILTINS:
        os.startfile(BUILTINS[key])  # noqa: S606
        return f"Abriendo {name}."

    # Un juego de Nodo se abre desde Nodo, que cuenta el tiempo jugado.
    game = nodo.match(name)
    if game:
        return nodo.open_game(game)

    lnk = _best_match(name)
    if lnk is not None:
        os.startfile(str(lnk))  # noqa: S606
        return f"Abriendo {lnk.stem}."

    if key in PROTOCOLS:
        os.startfile(PROTOCOLS[key])  # noqa: S606
        return f"Abriendo {name}."

    # último recurso: que Windows intente resolverlo
    try:
        os.startfile(key)  # noqa: S606
        return f"Abriendo {name}."
    except OSError:
        return f"No encontré {name} en la PC, Mr. C."


def close_app(name: str) -> str:
    key = normalize(name)
    proc = key if key.endswith(".exe") else f"{key}.exe"
    result = subprocess.run(
        ["taskkill", "/IM", proc, "/F"], capture_output=True, text=True
    )
    if result.returncode == 0:
        return f"Cerré {name}."
    # intento por título de ventana. taskkill devuelve 0 si cerró algo y 1 si no
    # encontró coincidencias; no dependemos del texto de salida (se localiza al
    # idioma de Windows: "SUCCESS"/"CORRECTO"/...).
    result = subprocess.run(
        ["taskkill", "/FI", f"WINDOWTITLE eq {name}*", "/F"],
        capture_output=True, text=True,
    )
    if result.returncode == 0:
        return f"Cerré {name}."
    return f"No encontré {name} abierto, Mr. C."
