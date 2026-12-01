# Handoff

## State (2026-12-01, v1.2.0)
Rediseño visual completo y entrada escrita. Tests: 160 verdes (+1 skip en Linux).
- `neo/ui/render.py`: orbe (núcleo iridiscente + HUD) y `brand_mark()` (logo/icono). Puro numpy+Pillow.
- `neo/ui/orb.py`: `appearance()` (movimiento) + `Orb` (30 fps, fundido entre estados, no dibuja oculto).
- `neo/audio/levels.py`: nivel de mic (listener) y de voz (tts) para que el orbe reaccione.
- `neo/ui/window.py`: barra lateral + chat + entrada de texto; `Assistant.submit_text()`.
- `neo/ui/overlay.py`: isla arriba de la pantalla con subtítulos en vivo.
- `neo/ui/tray.py`: icono de bandeja cambia con el estado.
- `tools/make_assets.py` → neo.ico, img/banner.png, img/neo-logo.png, img/neo-states.gif.
- `build.ps1`: assets + PyInstaller + piper/voices/.env a dist\NEO en un paso.
- Brand board en Figma: https://www.figma.com/design/jxgI8yKrIEKsAGYYO1A9BZ

## Next
1. Prueba física en Windows: `python main.py`, mirar orbe, overlay ("Neo, muestra el overlay"), entrada escrita, icono de bandeja.
2. Captura real de la ventana en Windows para reemplazar img/neo-ui.png (la actual se generó en Linux con Inter).
3. Video demo de 60 s; cliente MCP; modelo de wake word dedicado.

## Context
- Confirmaciones HIGH solo por voz (un "confirmo" escrito se rechaza a propósito).
- tests: `.venv\Scripts\python -m pytest -q`.
- git commit falla si el mensaje lleva " / ".
