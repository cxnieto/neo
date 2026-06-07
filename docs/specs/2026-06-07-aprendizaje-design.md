# NEO — Aprendizaje (Fase 6) — Diseño

Fecha: 2026-06-07
Estado: aprobado por Mr. C

## Objetivo
Que NEO aprenda de su uso: (1) **repetir lo que funcionó** y (2) **aprender atajos/alias**.

## Decisiones
- **Ambas** metas (decisión de Mr. C).
- **Experiencias (automático):** se aprovecha la señal sí/no que YA da la confirmación de
  planes del agente. Se feed-ea como few-shot al agente.
- **Alias (explícito):** Mr. C los enseña por voz; deterministas y fiables (encajan con la
  filosofía de NEO; sin riesgo de que el 7B invente alias basura).
- Switch maestro `LEARNING_ENABLED=1` (apagado de pánico, como AGENT/MEMORY).
- Aprendizaje **aditivo**: sin experiencias ni alias, NEO se comporta igual que hoy.

## Componentes
- **`learning.py` (nuevo) + `learning.db` (SQLite propio, gitignored):** patrón de
  `memory.py` (conexión por operación, API de módulo tolerante a fallos). Tablas
  `experiences` y `aliases`.
- **`config.py`:** `LEARNING_ENABLED`, `LEARNING_DB`, `LEARNING_HINTS` (cuántos ejemplos).
- **`intents.py`:** intent "cuando diga X abre Y" → `add_alias`; "olvida el alias X" →
  `forget_alias` (antes del olvida de memoria).
- **`agent.py`:** `propose` pide `learning.hints_for(text)` y lo pasa a `brain.propose_raw`.
- **`brain.py`:** `propose_raw(text, hints="")` anexa los hints al `AGENT_PROMPT`.
- **`app_launcher.py`:** `open_app` consulta `resolve_alias(nombre)` antes de la búsqueda
  difusa → el alias sirve para el camino rápido (regex) y el agente.
- **`neo.py`:** guarda el request junto a `pending_plan`; en la confirmación graba la
  experiencia (sí→ok / no→rejected / excepción→failed).

## Esquema SQLite
```sql
CREATE TABLE experiences (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  request TEXT NOT NULL,
  plan TEXT NOT NULL,          -- JSON de [{name,args}]
  outcome TEXT NOT NULL,       -- ok | rejected | failed
  created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE TABLE aliases (
  phrase TEXT PRIMARY KEY,     -- clave normalizada ("navegador")
  target TEXT NOT NULL,        -- "Brave"
  created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
```

## API (`learning.py`, módulo)
- `record(request, steps, outcome)` — steps = list de `{name,args}`.
- `hints_for(request, k) -> str` — top-k experiencias **aprobadas** por solapamiento de
  palabras, renderizadas como few-shot ("«pon música para concentrarme» → open_app(name=
  spotify), media_control(action=play)"). "" si no hay.
- `add_alias(phrase, target) -> str` (frase hablada) · `forget_alias(phrase) -> str` ·
  `resolve_alias(phrase) -> str|None`.

## Normalización de alias
`_alias_key`: minúsculas + sin acentos + colapsa espacios + quita artículos iniciales
(el/la/los/las/un/una/mi/mis) → "el navegador" y "navegador" resuelven igual.

## Manejo de errores
`learning.db` caído/corrupto → todo degrada a vacío/None; NEO sigue. Si `LEARNING_ENABLED=0`,
`get()` devuelve None y todo es no-op.

## Pruebas (headless)
- `record`+`hints_for`: aprobadas relevantes aparecen; rechazadas/fallidas excluidas;
  sin match → "".
- `add_alias`/`resolve_alias`/`forget_alias`: normalización y artículos.
- `intents.parse` reconoce "cuando diga X abre Y" y "olvida el alias X" sin romper lo demás.
- `app_launcher.open_app` consulta `resolve_alias` (monkeypatch, sin abrir apps reales).

## Fuera de alcance (YAGNI)
- Recuperación por embeddings.
- Aprendizaje automático de alias (se eligió explícito).
- Decaimiento/poda de experiencias (crecimiento aceptable para un solo usuario).
