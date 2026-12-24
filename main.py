"""Punto de entrada: ``python main.py [--hidden | --worker | --setup | --smoke]`` (equivale a ``python -m neo``)."""
from neo.__main__ import main

if __name__ == "__main__":
    raise SystemExit(main())
