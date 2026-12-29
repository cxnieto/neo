"""NEO, su proceso de fondo o su preparación. Es también la entrada del .exe."""
from __future__ import annotations

import sys


def main() -> int:
    if "--worker" in sys.argv:
        from neo.worker import main as run
    elif "--setup" in sys.argv:
        from neo.setup import main as run
    elif "--bench" in sys.argv:
        from neo.bench import main as bench
        return bench(["auto"])
    elif "--smoke" in sys.argv:
        from neo.smoke import main as run
    else:
        from neo.app import main as run
    return run() or 0


def _tell(error: str) -> None:
    """Sin consola, un fallo al arrancar no se ve: queda en un aviso y en un archivo."""
    import contextlib
    import tempfile
    from pathlib import Path

    path = Path(tempfile.gettempdir()) / "neo-arranque.txt"
    with contextlib.suppress(OSError):
        path.write_text(error, encoding="utf-8")
    if sys.platform == "win32" and sys.stderr is None:
        import ctypes

        ctypes.windll.user32.MessageBoxW(None, f"{error[-900:]}\n\n{path}", "NEO no pudo arrancar", 0x10)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception:
        import traceback

        _tell(traceback.format_exc())
        raise
