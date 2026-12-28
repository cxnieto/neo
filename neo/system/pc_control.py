from __future__ import annotations

import ctypes
import subprocess
import time
from collections.abc import Callable
from ctypes import wintypes
from datetime import datetime
from functools import lru_cache
from pathlib import Path

from neo.system import app_launcher


@lru_cache(maxsize=1)
def _user32():
    """user32.dll perezoso: el módulo se importa en cualquier SO (tests/CI)."""
    return ctypes.WinDLL("user32", use_last_error=True)


# --- teclas virtuales de volumen y multimedia ---
VK_VOLUME_MUTE = 0xAD
VK_VOLUME_DOWN = 0xAE
VK_VOLUME_UP = 0xAF
VK_MEDIA_NEXT = 0xB0
VK_MEDIA_PREV = 0xB1
VK_MEDIA_PLAY_PAUSE = 0xB3

KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_UNICODE = 0x0004
INPUT_KEYBOARD = 1


# ----------------------------------------------------------------------
# entrada de teclado (ctypes)
# ----------------------------------------------------------------------
def _tap(vk: int) -> None:
    _user32().keybd_event(vk, 0, 0, 0)
    _user32().keybd_event(vk, 0, KEYEVENTF_KEYUP, 0)


class _KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong)),
    ]


class _INPUT(ctypes.Structure):
    class _U(ctypes.Union):
        _fields_ = [("ki", _KEYBDINPUT)]

    _anonymous_ = ("u",)
    _fields_ = [("type", wintypes.DWORD), ("u", _U)]


def _send_unicode(text: str) -> None:
    inputs: list[_INPUT] = []
    for ch in text:
        for flags in (KEYEVENTF_UNICODE, KEYEVENTF_UNICODE | KEYEVENTF_KEYUP):
            inp = _INPUT()
            inp.type = INPUT_KEYBOARD
            inp.ki = _KEYBDINPUT(0, ord(ch), flags, 0, None)
            inputs.append(inp)
    n = len(inputs)
    arr = (_INPUT * n)(*inputs)
    _user32().SendInput(n, arr, ctypes.sizeof(_INPUT))


# ----------------------------------------------------------------------
# acciones expuestas como herramientas
# ----------------------------------------------------------------------
def open_app(name: str) -> str:
    return app_launcher.open_app(name)


def close_app(name: str) -> str:
    return app_launcher.close_app(name)


_STEP = 0.12  # cuánto sube/baja cada orden (12%)


def _endpoint():
    import comtypes
    from pycaw.pycaw import AudioUtilities

    comtypes.CoInitialize()  # necesario en el hilo trabajador; reentrante
    return AudioUtilities.GetSpeakers().EndpointVolume


def set_volume(direction: str, steps: int | None = None) -> str:
    direction = (direction or "").strip().lower()
    vol = _endpoint()

    if direction in ("mute", "silenciar", "silencio"):
        nuevo = 0 if not vol.GetMute() else 1
        vol.SetMute(nuevo, None)
        return "Silencio activado." if nuevo else "Silencio quitado."

    actual = vol.GetMasterVolumeLevelScalar()
    if direction in ("up", "subir", "mas", "más"):
        objetivo = min(1.0, actual + _STEP)
    else:
        objetivo = max(0.0, actual - _STEP)
    vol.SetMasterVolumeLevelScalar(objetivo, None)
    return f"Volumen al {round(objetivo * 100)} por ciento."


def volume() -> int:
    return round(_endpoint().GetMasterVolumeLevelScalar() * 100)


def set_volume_percent(percent: int) -> str:
    pct = max(0, min(100, int(percent)))
    vol = _endpoint()
    vol.SetMasterVolumeLevelScalar(pct / 100.0, None)
    if vol.GetMute() and pct > 0:
        vol.SetMute(0, None)
    return f"Volumen al {pct} por ciento."


def media_control(action: str) -> str:
    action = action.strip().lower()
    mapping = {
        "play": VK_MEDIA_PLAY_PAUSE, "pause": VK_MEDIA_PLAY_PAUSE,
        "pausa": VK_MEDIA_PLAY_PAUSE, "reproducir": VK_MEDIA_PLAY_PAUSE,
        "next": VK_MEDIA_NEXT, "siguiente": VK_MEDIA_NEXT,
        "prev": VK_MEDIA_PREV, "anterior": VK_MEDIA_PREV, "previous": VK_MEDIA_PREV,
    }
    vk = mapping.get(action)
    if vk is None:
        return f"No reconozco la acción multimedia '{action}'."
    _tap(vk)
    return "Listo."


def type_text(text: str) -> str:
    if not text:
        return "No había texto para escribir."
    _send_unicode(text)
    return "Escrito."


def open_url(url: str) -> str:
    import webbrowser

    url = (url or "").strip()
    if not url:
        return "No me diste una dirección, Mr. C."
    if not url.startswith(("http://", "https://")):
        url = "https://" + url
    webbrowser.open(url)
    return f"Abriendo {url}."


def show_desktop() -> str:
    """Minimiza todo y muestra el escritorio (Win+D)."""
    VK_LWIN, VK_D = 0x5B, 0x44
    _user32().keybd_event(VK_LWIN, 0, 0, 0)
    _user32().keybd_event(VK_D, 0, 0, 0)
    _user32().keybd_event(VK_D, 0, KEYEVENTF_KEYUP, 0)
    _user32().keybd_event(VK_LWIN, 0, KEYEVENTF_KEYUP, 0)
    return "Mostrando el escritorio."


def front_window() -> str:
    """Título de la ventana que tiene delante. Se mira, no se guarda."""
    text = ctypes.create_unicode_buffer(512)
    _user32().GetWindowTextW(_user32().GetForegroundWindow(), text, 512)
    return text.value


def snap_window(key: str, said: str) -> str:
    """Win + flecha, como lo harías tú: Windows recuerda el tamaño anterior."""
    arrow = {"left": 0x25, "up": 0x26, "right": 0x27, "down": 0x28}[key]
    extended = 0x0001  # sin esta marca, con el teclado numérico activo Windows escribe un número
    _user32().keybd_event(0x5B, 0, 0, 0)
    _user32().keybd_event(arrow, 0, extended, 0)
    _user32().keybd_event(arrow, 0, extended | KEYEVENTF_KEYUP, 0)
    _user32().keybd_event(0x5B, 0, KEYEVENTF_KEYUP, 0)
    return f"Ventana {said}."


_SEARCH_SECONDS = 4.0


def search_files(query: str) -> str:
    """Busca archivos por nombre en las carpetas del usuario (solo lee)."""
    query = (query or "").strip()
    if not query:
        return "¿Qué archivo busco, Mr. C?"
    roots = [Path.home() / d for d in ("Desktop", "Documents", "Downloads", "Pictures")]
    needle = query.lower()
    found: list[str] = []
    deadline = time.monotonic() + _SEARCH_SECONDS  # carpetas enormes: no colgar la voz
    for root in roots:
        if not root.exists():
            continue
        try:
            for p in root.rglob("*"):
                if time.monotonic() > deadline:
                    break
                if p.is_file() and needle in p.name.lower():
                    found.append(p.name)
                    if len(found) >= 5:
                        break
        except Exception:  # noqa: BLE001
            continue
        if len(found) >= 5:
            break
    if not found:
        return f"No encontré archivos con '{query}', Mr. C."
    if len(found) == 1:
        return f"Encontré {found[0]}, Mr. C."
    return "Encontré: " + ", ".join(found) + ", Mr. C."


def take_screenshot() -> str:
    from PIL import ImageGrab

    folder = Path.home() / "Pictures" / "NEO"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"captura_{datetime.now():%Y%m%d_%H%M%S}.png"
    ImageGrab.grab(all_screens=True).save(path)
    return f"Captura guardada en {path}."


def lock_pc() -> str:
    _user32().LockWorkStation()
    return "Bloqueando la PC."


def sleep_pc() -> str:
    ctypes.windll.powrprof.SetSuspendState(False, True, False)
    return "Suspendiendo la PC."


def shutdown_pc() -> str:
    subprocess.Popen(["shutdown", "/s", "/t", "0"])
    return "Apagando la PC."


def restart_pc() -> str:
    subprocess.Popen(["shutdown", "/r", "/t", "0"])
    return "Reiniciando la PC."


# Acciones que exigen confirmación verbal antes de ejecutarse.
SENSITIVE: dict[str, tuple[Callable[[], str], str]] = {
    "lock_pc": (lock_pc, "bloquear la PC"),
    "sleep_pc": (sleep_pc, "suspender la PC"),
    "shutdown_pc": (shutdown_pc, "apagar la PC"),
    "restart_pc": (restart_pc, "reiniciar la PC"),
}
