# NEO — Agente con plan confirmado (decisión de arquitectura #1) — Diseño

Fecha: 2026-06-07
Estado: aprobado por Mr. C

## Objetivo
Resolver la dualidad **regex vs LLM-agente**: que NEO pueda atender **órdenes
compuestas** ("abre Spotify, pon música y baja el volumen a la mitad") y **pedidos
por objetivo** ("ponme algo para concentrarme"), reusando la infraestructura de
herramientas que ya existe pero está apagada (`tools.py`, el tool-loop de `brain`,
el flujo de confirmación verbal).

Restricción de seguridad (decisión de Mr. C): **el agente confirma el plan antes de
actuar**. Una sola confirmación por plan.

## Decisiones
- **Híbrido:** las órdenes simples siguen por `intents.py` (regex, 0 latencia, fiable);
  lo compuesto / por objetivo / lo que regex no agarra → agente.
- **Enfoque 1 (tool-calls como plan diferido):** una ronda con el LLM + `tools.py`;
  las tool-calls que emite NO se ejecutan, se juntan como plan, se confirma y recién
  ahí se ejecutan en orden. Aprovecha el tool-calling nativo del qwen2.5.
- La **charla** también pasa por el agente; la red de seguridad del plan atrapa
  cualquier tool-call equivocada del 7B (pregunta antes de hacer nada).
- Switch maestro `AGENT_ENABLED` (0 = comportamiento actual).

## Componentes
- **`agent.py` (nuevo):** `Step`, `Plan` (`summary()`/`execute()`), `AgentResult`,
  `propose(brain, text)`, `looks_compound(text)`, y un registro `ACTIONS`
  (nombre → handler + frase en español). Aísla toda la lógica de agente; las partes
  puras (resumen, ruteo, parseo) se prueban sin LLM ni efectos.
- **`brain.py`:** método `propose_raw(text) -> (texto, tool_calls)` — una ronda Ollama
  con `tools=TOOLS`, sin ejecutar ni loop; usa `AGENT_PROMPT` + bloque de memoria.
  Degrada a conversación si Ollama no está.
- **`tools.py`:** se añade la herramienta `set_volume_percent` (ya existe en
  `pc_control`) para "volumen a la mitad".
- **`config.py` / `.env.example`:** `AGENT_ENABLED`, `AGENT_PROMPT`.
- **`neo.py`:** router + `self.pending_plan`; `_answer_confirmation` ejecuta el plan
  con el "sí".

## Flujo (router en `_handle_utterance`)
```
0. AGENT_ENABLED=0 → comportamiento clásico (regex → conversación)
1. ¿pending_action o pending_plan? → resolver confirmación (sí/no)
2. compound = looks_compound(texto)
   - si NO compuesto: cmd = intents.parse(texto); si matchea → ejecutar (regex)
3. resto → agent.propose(brain, texto)
   - solo texto → hablar (charla, sin confirmación)
   - plan       → pending_plan = plan; hablar summary() + "¿lo hago?"
4. "sí" con pending_plan → plan.execute() → hablar resultado
```

## Resumen y ejecución del plan
- `summary()`: une las frases con ", … y …": "Voy a abrir Spotify y poner el volumen
  al 50 por ciento. ¿Lo hago, Mr. C?". `type_text` se lee textual.
- `execute()`: ejecuta cada paso (try/except por paso); si uno falla, sigue y lo
  reporta. Devuelve "Listo: …". Las acciones sensibles dentro del plan ya quedaron
  cubiertas por la confirmación del plan (el resumen las nombra).

## Manejo de errores
- `propose` con Ollama caído/error → "No pude procesar eso, Mr. C.", sin plan.
- Tool-call con nombre desconocido → se descarta; plan vacío → se trata como charla.
- `execute` envuelve cada paso; reporta el que falle sin abortar el resto.

## Pruebas (headless)
- Puro: `_join_es`, `looks_compound`, `Plan.summary`, parseo `tool_calls`→`Plan`,
  validación descarta acciones desconocidas, `propose` con un `brain` falso.
- `Plan.execute` con handlers de `pc_control` monkeypatcheados (sin efectos reales):
  orden, agregación, error por paso.
- Smoke import de `brain`/`agent`.
- En vivo (mic+voz): lo prueba Mr. C con órdenes multi-paso.

## Fuera de alcance (YAGNI)
- Pasos dependientes que necesiten resultados intermedios (nuestras acciones son
  independientes).
- Planner JSON / cambio de modelo. Aprendizaje (Fase 6) viene después.
