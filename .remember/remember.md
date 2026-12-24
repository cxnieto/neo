# Handoff

## State (2026-12-24, v2.0.0b1, branch v2)
Los 8 hitos de NEO 2.0 están en código. Probado con sustitutos, y el .exe y el instalador bajo Wine.
Router medido en GitHub Actions (110/192 contra 71/192). En la PC real no se ha medido nada: ni latencia ni PDF.

## Next (en la PC de Mr. C)
1. `python -m neo --setup --console`, luego `python -m neo.selftest`.
2. `python -m neo.bench record` y `run`: primera línea base de latencia.
3. `python evals/routing.py --router --own`: el router ya está en `on`; si pierde con tu voz, ROUTER_MODE=shadow.
4. Volver a tomar img/neo-ui.png y capturar el panel con datos reales.

## Context
- Confirmaciones HIGH solo por voz (un "confirmo" escrito se rechaza a propósito).
- Rutas: BASE_DIR es el programa; DATA_DIR los datos (raíz del repo, o %LOCALAPPDATA%\\NEO instalado).
- Repos propios fijados por commit en requirements.txt; cited-rag y class-scribe apuntan a ramas con PR pendiente.
