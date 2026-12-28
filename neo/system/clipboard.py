"""Texto del portapapeles de Windows, con ctypes: no hace falta otra dependencia para dos llamadas."""
from __future__ import annotations

import ctypes
import time
from contextlib import contextmanager
from functools import lru_cache

_UNICODE, _MOVEABLE = 13, 0x0002


@lru_cache(maxsize=1)
def _api():
    user, kernel = ctypes.WinDLL("user32", use_last_error=True), ctypes.WinDLL("kernel32", use_last_error=True)
    # Sin declarar los tipos, un puntero de 64 bits se recorta a 32 y Windows cierra el programa.
    user.OpenClipboard.argtypes = [ctypes.c_void_p]
    user.GetClipboardData.argtypes, user.GetClipboardData.restype = [ctypes.c_uint], ctypes.c_void_p
    user.SetClipboardData.argtypes, user.SetClipboardData.restype = [ctypes.c_uint, ctypes.c_void_p], ctypes.c_void_p
    kernel.GlobalAlloc.argtypes, kernel.GlobalAlloc.restype = [ctypes.c_uint, ctypes.c_size_t], ctypes.c_void_p
    kernel.GlobalLock.argtypes, kernel.GlobalLock.restype = [ctypes.c_void_p], ctypes.c_void_p
    kernel.GlobalUnlock.argtypes = kernel.GlobalFree.argtypes = [ctypes.c_void_p]
    return user, kernel


@contextmanager
def _open():
    user, _ = _api()
    for _attempt in range(10):  # otro programa puede tenerlo abierto un instante
        if user.OpenClipboard(None):
            break
        time.sleep(0.02)
    else:
        raise OSError("otro programa está usando el portapapeles")
    try:
        yield
    finally:
        user.CloseClipboard()


def read() -> str:
    user, kernel = _api()
    with _open():
        handle = user.GetClipboardData(_UNICODE)
        if not handle or not (where := kernel.GlobalLock(handle)):
            return ""
        try:
            return ctypes.wstring_at(where).replace("\r\n", "\n")
        finally:
            kernel.GlobalUnlock(handle)


def write(text: str) -> None:
    user, kernel = _api()
    data = (text.replace("\r\n", "\n").replace("\n", "\r\n") + "\0").encode("utf-16-le")
    handle = kernel.GlobalAlloc(_MOVEABLE, len(data))
    if not handle:
        raise MemoryError("no hay memoria para copiar ese texto")
    ctypes.memmove(kernel.GlobalLock(handle), data, len(data))
    kernel.GlobalUnlock(handle)
    with _open():
        user.EmptyClipboard()
        if not user.SetClipboardData(_UNICODE, handle):  # si sale bien, la memoria ya es de Windows
            kernel.GlobalFree(handle)
            raise OSError("Windows no aceptó el texto")
