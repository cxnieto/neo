# NEO — Memoria persistente (Fase 4) — Diseño

Fecha: 2026-06-07
Estado: aprobado por Mr. C

## Objetivo
Que NEO recuerde **hechos de largo plazo sobre Mr. C** entre sesiones (al cerrar y
reabrir la app). Hoy `Brain.history` vive solo en RAM y se pierde al cerrar.

Fuera de alcance (YAGNI): persistir la conversación reciente, extracción automática
por el LLM, recuperación semántica con embeddings.

## Decisiones
- **Alcance:** solo hechos de largo plazo (no historial de conversación).
- **Captura:** explícita y determinista vía `intents.py` ("recuerda que…", "olvida…",
  "¿qué recuerdas de mí?"). No depende del qwen 7B.
- **Almacén:** SQLite (`memory.db`) con `sqlite3` de la stdlib. 100% offline.
- **Recuperación:** inyectar **todos** los hechos (hasta un tope) en el system prompt
  en cada `ask()`. Simple y fiable para decenas de hechos.

## Componentes
- **`memory.py` (nuevo):** clase `Memory` (capa de datos) + funciones de módulo que
  devuelven la frase hablada y centralizan el manejo de errores. Conexión SQLite
  **por operación** (evita el problema de `check_same_thread` entre el hilo worker y
  el principal de NEO).
- **`intents.py` (editar):** reconoce los verbos de memoria ANTES del dictado.
- **`brain.py` (editar):** compone el mensaje *system* = `SYSTEM_PROMPT` + bloque de
  memoria en cada `ask()`.
- **`config.py` / `.env.example` (editar):** `MEMORY_ENABLED`, `MEMORY_DB`,
  `MEMORY_MAX_FACTS`.
- **`.gitignore` (editar):** ignora `memory.db` (datos personales).

## Esquema SQLite
```sql
CREATE TABLE IF NOT EXISTS facts (
  id         INTEGER PRIMARY KEY AUTOINCREMENT,
  content    TEXT NOT NULL,
  category   TEXT,
  created_at TEXT NOT NULL DEFAULT (datetime('now')),
  updated_at TEXT
);
```

## API
Capa de datos (`Memory`):
- `add(text, category=None) -> int` — inserta con dedup por contenido normalizado.
- `all(limit=None) -> list[Fact]` — orden de creación.
- `forget(query) -> list[str]` — borra los que contienen `query`; devuelve lo borrado.
- `as_prompt_block(limit=None) -> str` — render compacto ("" si vacío).

Capa de voz (módulo, devuelven la frase a hablar, nunca lanzan):
- `remember(text) -> str`
- `forget(query) -> str`
- `recall() -> str`
- `prompt_block() -> str`  (para `brain.py`; "" si deshabilitado/vacío/error)

## Patrones de voz (intents)
- "recuerda que …" / "recuérdame …" / "memoriza …" / "ten presente que …" → guardar.
- "olvida que …" / "olvida lo de …" → borrar coincidencias.
- "¿qué recuerdas de mí?" / "¿qué sabes de mí?" → resumen hablado.
- Actualizar = olvida + recuerda (sin verbo dedicado en v1).

## Manejo de errores
La memoria es un *enhancement*: si SQLite falla, NEO loguea y sigue. Las funciones de
voz devuelven una disculpa; `prompt_block()` devuelve "". Nunca tumba al asistente.

## Pruebas (headless)
- `Memory`: add/dedup/all/forget/as_prompt_block con db temporal.
- `intents.parse`: reconoce los 3 patrones y no rompe las órdenes existentes.
- Smoke import de `brain.py`/`config.py`.
- En vivo (mic + voz): lo prueba Mr. C.
