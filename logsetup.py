from __future__ import annotations

import logging
import sys
import threading
from logging.handlers import RotatingFileHandler
from pathlib import Path

if getattr(sys, "frozen", False):
    _BASE = Path(sys.executable).parent
else:
    _BASE = Path(__file__).parent
LOG_PATH = _BASE / "neo.log"

_configured = False


def configure(level: int = logging.INFO) -> logging.Logger:
    """Configura el logging de NEO a archivo (rotativo) + stderr. Idempotente.

    Bajo ``pythonw`` no hay consola, así que el archivo ``neo.log`` es la única
    forma de saber qué pasó en una prueba en vivo. También captura las excepciones
    no controladas del hilo principal y de los hilos trabajadores.
    """
    global _configured
    root = logging.getLogger()
    if _configured:
        return root

    root.setLevel(level)
    fmt = logging.Formatter(
        "%(asctime)s %(levelname)s %(name)s: %(message)s", "%Y-%m-%d %H:%M:%S"
    )

    file_handler = RotatingFileHandler(
        LOG_PATH, maxBytes=512_000, backupCount=3, encoding="utf-8"
    )
    file_handler.setFormatter(fmt)
    root.addHandler(file_handler)

    stream_handler = logging.StreamHandler(sys.stderr)
    stream_handler.setFormatter(fmt)
    root.addHandler(stream_handler)

    _install_excepthooks(root)
    _configured = True
    root.info("Logging configurado -> %s", LOG_PATH)
    return root


def _install_excepthooks(root: logging.Logger) -> None:
    def _hook(exc_type, exc, tb):  # noqa: ANN001
        root.critical("Excepción no controlada", exc_info=(exc_type, exc, tb))

    sys.excepthook = _hook

    def _thread_hook(args):  # noqa: ANN001
        name = args.thread.name if args.thread else "?"
        root.critical(
            "Excepción en el hilo %s", name,
            exc_info=(args.exc_type, args.exc_value, args.exc_traceback),
        )

    threading.excepthook = _thread_hook
