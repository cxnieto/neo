from __future__ import annotations

import ctypes
import subprocess
from ctypes import wintypes
from datetime import datetime
from pathlib import Path
from typing import Callable

user32 = ctypes.WinDLL("user32", use_last_error=True)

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

# Apps conocidas: alias hablado -> (comando para abrir, nombre de proceso para cerrar)
KNOWN_APPS: dict[str, tuple[str, str]] = {
    "chrome": ("chrome", "chrome.exe"),
    "google chrome": ("chrome", "chrome.exe"),
    "edge": ("msedge", "msedge.exe"),
    "vs code": ("code", "Code.exe"),
    "visual studio code": ("code", "Code.exe"),
    "code": ("code", "Code.exe"),
    "spotify": ("spotify", "Spotify.exe"),
    "discord": ("discord", "Discord.exe"),
    "explorador": ("explorer", "explorer.exe"),
    "explorador de archivos": ("explorer", "explorer.exe"),
    "bloc de notas": ("notepad", "notepad.exe"),
    "notepad": ("notepad", "notepad.exe"),
    "calculadora": ("calc", "CalculatorApp.exe"),
    "terminal": ("wt", "WindowsTerminal.exe"),
    "steam": ("steam", "steam.exe"),
}


# ----------------------------------------------------------------------
# entrada de teclado (ctypes)
# ----------------------------------------------------------------------
def _tap(vk: int) -> None:
    user32.keybd_event(vk, 0, 0, 0)
    user32.keybd_event(vk, 0, KEYEVENTF_KEYUP, 0)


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
    user32.SendInput(n, arr, ctypes.sizeof(_INPUT))


# ----------------------------------------------------------------------
# acciones expuestas como herramientas
# ----------------------------------------------------------------------
def open_app(name: str) -> str:
    key = name.strip().lower()
    command = KNOWN_APPS.get(key, (key, ""))[0]
    try:
        subprocess.Popen(["cmd", "/c", "start", "", command], shell=False)
        return f"Abriendo {name}."
    except Exception as exc:  # noqa: BLE001
        return f"No pude abrir {name}: {exc}"


def close_app(name: str) -> str:
    key = name.strip().lower()
    proc = KNOWN_APPS.get(key, ("", ""))[1]
    if not proc:
        proc = key if key.endswith(".exe") else f"{key}.exe"
    result = subprocess.run(
        ["taskkill", "/IM", proc, "/F"], capture_output=True, text=True
    )
    if result.returncode == 0:
        return f"Cerré {name}."
    return f"No encontré {name} abierto."


def set_volume(direction: str, steps: int = 5) -> str:
    direction = direction.strip().lower()
    if direction in ("mute", "silenciar", "silencio"):
        _tap(VK_VOLUME_MUTE)
        return "Silencio alternado."
    vk = VK_VOLUME_UP if direction in ("up", "subir", "mas", "más") else VK_VOLUME_DOWN
    for _ in range(max(1, min(steps, 50))):
        _tap(vk)
    verb = "Subí" if vk == VK_VOLUME_UP else "Bajé"
    return f"{verb} el volumen."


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


def take_screenshot() -> str:
    from PIL import ImageGrab

    folder = Path.home() / "Pictures" / "NEO"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"captura_{datetime.now():%Y%m%d_%H%M%S}.png"
    ImageGrab.grab(all_screens=True).save(path)
    return f"Captura guardada en {path}."


def lock_pc() -> str:
    user32.LockWorkStation()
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
