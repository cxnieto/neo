"""Proceso de fondo de NEO: panel web y trabajos largos. La voz no lo espera nunca.

    python -m neo.worker      abre http://127.0.0.1:8020
"""
from __future__ import annotations

import logging
import subprocess
import sys
import threading

from neo import config, logsetup
from neo.paths import BASE_DIR, FROZEN

log = logging.getLogger("neo.worker")


def main() -> int:
    import uvicorn

    from neo.jobs import Jobs
    from neo.panel.app import create_app
    from neo.store import Store

    logsetup.configure(name="worker.log")
    store = Store()
    jobs = Jobs(store)
    threading.Thread(target=jobs.forever, name="neo-jobs", daemon=True).start()
    try:
        uvicorn.run(create_app(store, jobs), host="127.0.0.1", port=config.PANEL_PORT, log_config=None)
    finally:
        jobs.stop()
    return 0


def spawn() -> subprocess.Popen | None:
    """Lo lanza la aplicación de voz. Si el puerto ya está ocupado, ese proceso termina solo."""
    if not config.WORKER_ENABLED:
        return None
    command = [sys.executable, "--worker"] if FROZEN else [sys.executable, "-m", "neo.worker"]
    try:
        return subprocess.Popen(command, cwd=BASE_DIR, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except OSError:
        log.exception("No pude lanzar el proceso de fondo")
        return None


if __name__ == "__main__":
    raise SystemExit(main())
