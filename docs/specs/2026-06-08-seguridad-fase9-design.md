# Fase 9 — Capa de seguridad (diseño)

Fecha: 2026-06-08
Estado: aprobado por Mr. C (brainstorming)

## Problema

NEO ejecuta acciones reales y destructivas por voz (apagar, reiniciar, cerrar
apps, teclear texto). El modelo de riesgo está **disperso** en tres sitios con
criterios distintos, lo que deja huecos concretos:

1. **El agente esquiva el modelo de sensibilidad.** `agent.ACTIONS` incluye
   `shutdown_pc`/`restart_pc`/`lock_pc`/`sleep_pc`. Si el LLM (qwen2.5:7b)
   alucina un paso destructivo dentro de un plan, `Plan.execute()` lo corre
   directo y todo el plan se aprueba con un genérico "¿lo hago?". La ruta regex
   (`intents.py`) sí trata "apaga" con una confirmación explícita; la ruta del
   agente no.
2. **`type_text` sin confirmación.** NEO teclea texto arbitrario (`SendInput`)
   en la ventana enfocada. Un falso disparo de "escribe…" mete texto en lo que
   esté al frente (terminal, chat, campo de contraseña).
3. **Sin auditoría.** `neo.log` existe pero no hay un registro estructurado de
   qué acción ejecutó NEO, cuándo y si se confirmó. Si se dispara solo, no hay
   rastro limpio.
4. **Confirmación floja.** `_AFFIRM` incluye "eso/ok/claro/dale". Un "claro"
   oído de pasada (p. ej. en una llamada de Discord) durante los 12s de la
   ventana de confirmación podría aprobar una acción.
5. **Sin freno de pánico por voz.** Si NEO entra en falsos disparos, solo se
   corta con el mouse en la bandeja.

## Objetivo

Capa de seguridad completa que cubra los 5 huecos, con una **fuente única de
verdad** para el riesgo por acción. Aditiva: sin datos/sin reconocer una acción,
el comportamiento por defecto es **más** seguro, nunca menos.

## Enfoque elegido

**Módulo `safety.py`** como fuente única de verdad (de 3 enfoques evaluados;
descartados: decorador en `pc_control` porque la confirmación es asíncrona por
voz y no puede bloquear dentro del handler; y parches sueltos porque esparcen
aún más el modelo de riesgo). Sigue el patrón modular de NEO (`memory.py`,
`learning.py`, `persona.py`, `vision.py`): módulo enfocado con API tolerante a
fallos que `intents`/`agent`/`neo` consultan.

## Diseño

### 1. Tiers de riesgo

`safety.py` declara el tier de cada acción en un solo sitio. Los nombres
coinciden con `tools.TOOLS` / `agent.ACTIONS` / los handlers de `pc_control`.

| Acción | Tier | Razón |
|---|---|---|
| `open_app` | LOW | reversible |
| `set_volume` / `set_volume_percent` | LOW | trivial |
| `media_control` | LOW | trivial |
| `take_screenshot` | LOW | inocuo |
| `close_app` | CONFIRM | puede perder trabajo sin guardar |
| `type_text` | CONFIRM | teclea en la ventana enfocada (riesgo contraseña/terminal) |
| `lock_pc` / `sleep_pc` | CONFIRM | molesto pero reversible |
| `shutdown_pc` / `restart_pc` | HIGH | pierde trabajo, no reversible por voz |

**Fail-safe:** una acción no declarada se trata como **CONFIRM** (lo desconocido
se confirma, nunca se ejecuta a ciegas).

### 2. Política de confirmación por tier

- **LOW** → ejecuta y audita. Sin fricción.
- **CONFIRM** → NEO pregunta "¿lo hago?"; acepta el set normal de afirmación
  ("sí/ok/dale/claro/…") en la ventana de `CONFIRM_SECONDS` (12s). Comportamiento
  de hoy.
- **HIGH** → confirmación **estricta**: NEO dice *"Voy a apagar la PC. Di
  'confirmo' para hacerlo, Mr. C."* y solo acepta el set estricto
  `{confirmo, confirmado, procede, hazlo}`. **No** acepta "sí/ok/claro/dale/eso".
  Neutraliza el "claro" oído de pasada (hueco #4).

**Planes del agente (arregla hueco #1):** el tier de un plan = **máximo** de los
tiers de sus pasos. Si el qwen mete un `shutdown_pc`, el plan completo exige
confirmación HIGH estricta, no un "¿lo hago?" genérico.

### 3. Auditoría

- Nuevo `audit.log` (gitignored, rotativo) escrito por `safety.audit(...)` con un
  logger dedicado al estilo de `logsetup.py`.
- Una línea legible por evento:
  `timestamp | EXEC | accion | tier | confirmed=yes/no | outcome | args`.
- También registra: confirmaciones rechazadas (`REJECT`), canceladas y eventos de
  pánico (`PANIC`).
- **Redacción:** los args de `type_text` nunca se loguean literales → solo el
  conteo, p. ej. `text=<27 chars>`. El resto de args (nombres de app, % de
  volumen, dirección) van tal cual.
- Tolerante: si el log falla, jamás rompe la acción (try/except que traga).

### 4. Freno de pánico por voz

- Frases: `{detente, para todo, cancela todo, alto, silencio total}` (normalizadas
  sin acentos).
- Se chequea en `neo._handle_utterance` **antes** del ruteo normal, sobre el
  comando ya resuelto por `_resolve`. Así funciona automáticamente dentro de la
  ventana activa/confirmación (ya está "activo") o con wake word fuera de ella
  ("Neo, detente"). No requiere un nuevo camino de escucha siempre-activa.
- Efecto: limpia `pending_action` + `pending_plan`, audita `PANIC`, NEO dice
  *"Cancelado, Mr. C. Aquí me detengo."* y **sigue escuchando**.
- Límite conocido: no interrumpe a NEO a media frase (el `listener` está en pausa
  mientras `_speak` reproduce). El momento peligroso es la ventana de
  confirmación, que el pánico sí cubre. Barge-in queda fuera de alcance.

### 5. Cableado (aditivo, sin romper lo de hoy)

`safety.py` (API de módulo, tolerante a fallos):

- `tier(action: str) -> str` — devuelve `"LOW"|"CONFIRM"|"HIGH"`; desconocido → `"CONFIRM"`.
- `plan_tier(step_names: list[str]) -> str` — máximo tier de los pasos.
- `needs_confirm(tier: str) -> bool` — `tier != "LOW"`.
- `affirm_ok(text: str, tier: str) -> bool` — set estricto si HIGH, normal si CONFIRM.
- `is_panic(text: str) -> bool`.
- `audit(event, action, tier, *, confirmed=None, outcome="", args=None)`.
- Constantes de set de afirmación movidas/centralizadas aquí (hoy en `neo._AFFIRM`).

Cambios en módulos existentes:

- `intents.Command` gana `action: str` (nombre canónico) para que `neo` pueda
  clasificar y auditar. Las acciones sensibles dejan de codificar a mano
  `mode="confirm"`: el tier sale de `safety`. Las acciones LOW siguen como
  `mode="do"` pero con `action` poblado para la auditoría.
- `neo._run_command` / `_classic`: tras obtener el `Command`, consulta
  `safety.tier(cmd.action)`. LOW → ejecuta + `audit("EXEC", confirmed=False)`.
  CONFIRM/HIGH → `pending_action` + prompt según tier.
- `neo._answer_confirmation`: usa `safety.affirm_ok(text, tier)` en vez del
  `_AFFIRM` crudo; guarda el tier pendiente para saber qué estrictez aplicar;
  audita el `EXEC`/`REJECT` con `confirmed=True/False`.
- `agent.Plan`: nuevo método `tier()` (= `safety.plan_tier([s.name ...])`);
  `execute()` audita cada paso ejecutado. `neo._agent`: si `plan.tier()` ≥
  CONFIRM → `pending_plan` con el prompt de la estrictez correspondiente; si LOW
  → puede seguir pidiendo el "¿lo hago?" actual (no se relaja la seguridad).
- `neo._handle_utterance`: chequeo de `safety.is_panic` al principio.
- `config.py`/`.env.example`: `SECURITY_AUDIT=1`, `AUDIT_LOG=<base>/audit.log`,
  `PANIC_ENABLED=1`. `.gitignore` ignora `audit.log`.

### 6. Testing

- `tests` unittest headless (sin deps nuevas, patrón del proyecto):
  - `tier()` por acción + fail-safe del desconocido = CONFIRM.
  - `affirm_ok`: HIGH rechaza "sí/ok/claro/dale/eso" y acepta "confirmo/procede";
    CONFIRM acepta "sí".
  - `plan_tier` = máximo (plan con `shutdown_pc` → HIGH).
  - `is_panic` reconoce las frases y descarta texto normal.
  - `audit` redacta `type_text` (no aparece el texto, sí el conteo) y escribe una
    línea bien formada.
- `selftest.py`: sección de seguridad — HIGH rechaza un "sí" casual, pánico
  reconocido, auditoría escribe línea en un `audit.log` temporal.
- Objetivo: mantener verde la suite (hoy 49/49) + los nuevos casos.

## Fuera de alcance (YAGNI)

- Barge-in (interrumpir a NEO a media frase): requiere TTS interrumpible y
  re-arquitectura del hilo de habla.
- Sandbox de procesos / firmas de binarios (Fase 9 "auto-mejora"): no aplica al
  riesgo real de un asistente de voz personal.
- Pausa total del listener por voz: queda en la bandeja (no se puede reanudar por
  voz si el micro está apagado).
- Autenticación por voz / biometría del hablante: desproporcionado para un equipo
  personal de un solo usuario.

## Criterio de éxito

- Una orden "apaga la PC" (regex o agente) nunca se ejecuta con un "sí/ok/claro"
  casual; exige "confirmo".
- Un plan del agente con un paso destructivo hereda HIGH y pide confirmación
  estricta.
- Cada acción ejecutada deja una línea en `audit.log` (con `type_text` redactado).
- "Neo, detente" / "detente" en la ventana de confirmación cancela lo pendiente.
- Suite headless verde + selftest con sección de seguridad en verde.
