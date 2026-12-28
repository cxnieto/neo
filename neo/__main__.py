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


if __name__ == "__main__":
    raise SystemExit(main())
