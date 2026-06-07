# NEO — Personalidad en datos (Fase 7) — Diseño

Fecha: 2026-06-07
Estado: aprobado por Mr. C

## Objetivo
Sacar la personalidad de NEO de los strings hardcodeados (`config.SYSTEM_PROMPT` y
`config.AGENT_PROMPT`) a un archivo editable, para poder ajustar tono/trato/estilo sin
tocar código. Base para la Fase 6.

## Alcance (decisión de Mr. C)
Solo **archivo editable** (NEO lo lee; Mr. C lo edita a mano). Sin ajuste por voz (YAGNI).

## Enfoque elegido (de 3)
**A:** `persona.py` arma los prompts desde `personality.json`; `config` los expone. Así
`brain.py` no cambia (sigue usando `config.SYSTEM_PROMPT/AGENT_PROMPT`) y la base de
persona se reutiliza entre el prompt conversacional y el de agente.

## Componentes
- **`personality.json` (nuevo, commiteado con los valores actuales):** campos `name`,
  `user_name`, `user_address`, `language`, `tone` (lista), `style` (lista), `quirks`
  (lista, opcional).
- **`persona.py` (nuevo):** sin dependencia de `config` (evita ciclo; lee la ruta de
  `PERSONALITY_FILE` por env).
  - `load() -> dict` — lee el JSON; si falta/corrupto → `DEFAULT`; si parcial → merge con
    defaults. Nunca crashea.
  - `system_prompt() -> str` — prompt conversacional (persona + "otra parte controla la
    PC, tú no ejecutas").
  - `agent_prompt() -> str` — prompt de agente (persona + guía de herramientas).
  - Preámbulo de persona común (nombre, trato, tono, estilo, quirks); cada prompt añade
    sus reglas.
- **`config.py`:** `import persona`; `SYSTEM_PROMPT = persona.system_prompt()`,
  `AGENT_PROMPT = persona.agent_prompt()`. Se quitan los strings hardcodeados.
- **`.env.example`:** documenta `PERSONALITY_FILE`.

## Límite honesto de v1
La personalidad gobierna **los prompts** (lo que ve el LLM). Las respuestas deterministas
de `intents`/`memory`/`agent` siguen diciendo "Mr. C" literal. Cambiar `user_address`
afecta al LLM, no a esas frases fijas. Hilar el trato por todos los módulos es un refactor
mayor → fuera de v1. Con el default "Mr. C" no se nota.

## Manejo de errores
JSON faltante/corrupto/parcial → defaults + log; NEO arranca igual.

## Pruebas (headless)
- `persona.load`: sin archivo→defaults; válido→campos; parcial→merge; JSON inválido→
  defaults sin crash.
- `system_prompt()`/`agent_prompt()` contienen nombre, trato y reglas clave; el de agente
  menciona herramientas.
- `config.SYSTEM_PROMPT/AGENT_PROMPT` siguen siendo strings no vacíos; los 25 tests
  previos siguen verdes.

## Fuera de alcance (YAGNI)
- Ajuste de personalidad por voz.
- Hilar `user_address` por los módulos deterministas.
