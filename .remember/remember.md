# Handoff

## State
NEO (C:\Proyectos\neo, branch main) al día. Esta sesión: arreglé bug de hora (intent determinista), freeze crítico (try/finally en `_speak` + watchdog), orbe 60fps sin flicker, ícono neo.ico (ventana+bandeja). Empaqueté `dist\NEO\NEO.exe` (PyInstaller onedir, acceso directo en Escritorio). Commits `fc423fc` (features+fixes) y `7e8b98c` (packaging). 116/116 tests verde.

## Next (CONFIRMADO por Mr. C para mañana, en orden)
1. **GPU al exe**: bundlear las DLLs de CUDA (cublas64_12.dll, cudnn) desde `.venv\Lib\site-packages\nvidia\*\bin` vía `--add-binary`, y ajustar `stt.py` para añadir al PATH la carpeta del exe (`sys._MEIPASS`/exe dir) cuando `sys.frozen` (hoy añade el PATH del .venv que no existe congelado → cae a CPU).
2. **build.ps1**: script que haga el build PyInstaller + copie piper\, voices\, .env, neo.ico a dist\NEO\ en un solo paso.
3. (Cuando Mr. C pueda) prueba FÍSICA por voz: hora, que ya no se congela, barge-in, orbe fluido.

## Context
- exe corre STT en CPU (no halla cublas64_12.dll); desde fuente sí usa GPU.
- Tras cada build hay que copiar piper\, voices\, .env, neo.ico a dist\NEO\ (gitignored).
- tests: `$env:PYTHONPATH='C:\Proyectos\neo'; .venv\Scripts\python -m unittest discover -s tests -t tests -p 'test_*.py'`.
- MySQL XAMPP: corrupción InnoDB benigna, NO tocar (ver memoria project_inventory_app). Equipo: reparación Windows + apps GUI borradas hechas.
- git commit falla si el mensaje lleva " / ".
