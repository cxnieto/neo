"""El botón «Medir» del panel: lanza ``neo.bench auto`` en su propio proceso y lee lo que deja."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

from neo.bench import RESULTS
from neo.paths import BASE_DIR, FROZEN


class Measuring:
    def __init__(self, folder: Path = RESULTS) -> None:
        self.folder = folder
        self.process: subprocess.Popen | None = None

    def start(self) -> None:
        if self.running:
            raise ValueError("ya estoy midiendo")
        self.folder.mkdir(parents=True, exist_ok=True)
        (self.folder / "progress.json").unlink(missing_ok=True)
        command = [sys.executable, "--bench"] if FROZEN else [sys.executable, "-m", "neo.bench", "auto"]
        self.process = subprocess.Popen(command, cwd=BASE_DIR, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                        stderr=subprocess.DEVNULL,
                                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))

    @property
    def running(self) -> bool:
        return self.process is not None and self.process.poll() is None

    def state(self) -> dict[str, Any]:
        progress = self._read(self.folder / "progress.json")
        reports = sorted(p for p in self.folder.glob("*.json") if p.name != "progress.json")
        last = self._read(reports[-1]) if reports else {}
        error = "" if self.running else progress.get("error", "")
        if not self.running and self.process is not None and self.process.returncode and not error:
            error = "La medición se cerró antes de terminar"
        return {"running": self.running, "done": progress.get("done", 0), "of": progress.get("of", 60), "error": error,
                "last": {k: last[k] for k in ("machine", "summary")} if last else None}

    @staticmethod
    def _read(path: Path) -> dict[str, Any]:
        try:
            return json.loads(path.read_text("utf-8"))
        except (OSError, ValueError):
            return {}
