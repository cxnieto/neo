# Capa de seguridad (Fase 9) — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Centralizar el riesgo por acción de NEO en un módulo `safety.py` (tiers, confirmación estricta para acciones destructivas, auditoría redactada y freno de pánico por voz), cerrando los 5 huecos del modelo actual.

**Architecture:** `safety.py` es la fuente única de verdad: declara el tier de cada acción (`LOW`/`CONFIRM`/`HIGH`), valida afirmaciones según tier, detecta frases de pánico y escribe un `audit.log` redactado. `intents.py`, `agent.py` y `neo.py` lo consultan. Aditivo: lo desconocido se trata como CONFIRM (fail-safe), y sin auditoría/pánico activados el comportamiento es el de hoy.

**Tech Stack:** Python 3.12, stdlib (`logging.handlers.RotatingFileHandler`, `unicodedata`), `unittest` headless. Sin dependencias nuevas.

**Spec:** `docs/specs/2026-06-08-seguridad-fase9-design.md`

**Cómo correr los tests:** desde `C:\Proyectos\neo`:
`.venv\Scripts\python.exe -m unittest discover -s tests -v`
Un test suelto: `.venv\Scripts\python.exe -m unittest tests.test_safety -v`

---

### Task 1: `config.py` — flags de seguridad

**Files:**
- Modify: `config.py` (tras el bloque de LEARNING, ~línea 91)

- [ ] **Step 1: Añadir los flags de configuración**

En `config.py`, justo después de la línea `LEARNING_HINTS: int = int(os.getenv("LEARNING_HINTS", "3"))` (línea 91) y antes del comentario de Personalidad, insertar:

```python

# Seguridad (Fase 9): auditoría de acciones + freno de pánico por voz
SECURITY_AUDIT: bool = os.getenv("SECURITY_AUDIT", "1") == "1"
AUDIT_LOG: str = os.getenv("AUDIT_LOG", str(_BASE / "audit.log"))
PANIC_ENABLED: bool = os.getenv("PANIC_ENABLED", "1") == "1"
```

- [ ] **Step 2: Verificar que importa sin error**

Run: `.venv\Scripts\python.exe -c "import config; print(config.SECURITY_AUDIT, config.AUDIT_LOG, config.PANIC_ENABLED)"`
Expected: imprime `True <ruta>\audit.log True`

- [ ] **Step 3: Commit**

```bash
git add config.py
git commit -m "config: flags de seguridad (auditoria + panico)"
```

---

### Task 2: `safety.py` — tiers, afirmaciones, pánico, prompt

**Files:**
- Create: `safety.py`
- Test: `tests/test_safety.py`

- [ ] **Step 1: Escribir los tests de clasificación y afirmación**

Crear `tests/test_safety.py`:

```python
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import safety


class TestTier(unittest.TestCase):
    def test_low(self):
        for a in ("open_app", "set_volume", "set_volume_percent",
                  "media_control", "take_screenshot"):
            self.assertEqual(safety.tier(a), safety.LOW, a)

    def test_confirm(self):
        for a in ("close_app", "type_text", "lock_pc", "sleep_pc"):
            self.assertEqual(safety.tier(a), safety.CONFIRM, a)

    def test_high(self):
        for a in ("shutdown_pc", "restart_pc"):
            self.assertEqual(safety.tier(a), safety.HIGH, a)

    def test_desconocido_es_confirm(self):
        self.assertEqual(safety.tier("hackear_nasa"), safety.CONFIRM)
        self.assertEqual(safety.tier(""), safety.CONFIRM)


class TestPlanTier(unittest.TestCase):
    def test_maximo(self):
        self.assertEqual(safety.plan_tier(["open_app", "set_volume"]), safety.LOW)
        self.assertEqual(safety.plan_tier(["open_app", "close_app"]), safety.CONFIRM)
        self.assertEqual(safety.plan_tier(["open_app", "shutdown_pc"]), safety.HIGH)

    def test_vacio_es_low(self):
        self.assertEqual(safety.plan_tier([]), safety.LOW)


class TestNeedsConfirm(unittest.TestCase):
    def test_low_no(self):
        self.assertFalse(safety.needs_confirm(safety.LOW))

    def test_confirm_high_si(self):
        self.assertTrue(safety.needs_confirm(safety.CONFIRM))
        self.assertTrue(safety.needs_confirm(safety.HIGH))


class TestAffirmOk(unittest.TestCase):
    def test_confirm_acepta_casual(self):
        self.assertTrue(safety.affirm_ok("sí", safety.CONFIRM))
        self.assertTrue(safety.affirm_ok("ok dale", safety.CONFIRM))
        self.assertTrue(safety.affirm_ok("confirmo", safety.CONFIRM))

    def test_high_rechaza_casual(self):
        for w in ("sí", "ok", "claro", "dale", "eso", "okay"):
            self.assertFalse(safety.affirm_ok(w, safety.HIGH), w)

    def test_high_acepta_estricto(self):
        for w in ("confirmo", "confirmado", "procede", "hazlo"):
            self.assertTrue(safety.affirm_ok(w, safety.HIGH), w)

    def test_negate(self):
        self.assertTrue(safety.is_negate("no"))
        self.assertTrue(safety.is_negate("cancela"))
        self.assertFalse(safety.is_negate("confirmo"))


class TestPanic(unittest.TestCase):
    def test_frases(self):
        for p in ("detente", "para todo", "cancela todo", "alto", "silencio total"):
            self.assertTrue(safety.is_panic(p), p)

    def test_dentro_de_frase(self):
        self.assertTrue(safety.is_panic("neo detente por favor"))

    def test_texto_normal_no(self):
        self.assertFalse(safety.is_panic("abre spotify"))
        self.assertFalse(safety.is_panic("sube el volumen"))


class TestConfirmPrompt(unittest.TestCase):
    def test_confirm(self):
        s = safety.confirm_prompt(safety.CONFIRM, "cerrar Spotify")
        self.assertIn("cerrar Spotify", s)
        self.assertIn("¿Lo hago", s)

    def test_high_pide_confirmo(self):
        s = safety.confirm_prompt(safety.HIGH, "apagar la PC")
        self.assertIn("apagar la PC", s)
        self.assertIn("confirmo", s.lower())


if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 2: Correr el test para verlo fallar**

Run: `.venv\Scripts\python.exe -m unittest tests.test_safety -v`
Expected: FAIL con `ModuleNotFoundError: No module named 'safety'`

- [ ] **Step 3: Escribir `safety.py` (sin la auditoría todavía)**

Crear `safety.py`:

```python
from __future__ import annotations

import logging
import unicodedata
from typing import Iterable

import config

log = logging.getLogger("neo.safety")

LOW, CONFIRM, HIGH = "LOW", "CONFIRM", "HIGH"

# Fuente única de verdad: riesgo por acción. Los nombres coinciden con
# tools.TOOLS / agent.ACTIONS / los handlers de pc_control.
_TIERS: dict[str, str] = {
    "open_app": LOW,
    "set_volume": LOW,
    "set_volume_percent": LOW,
    "media_control": LOW,
    "take_screenshot": LOW,
    "close_app": CONFIRM,
    "type_text": CONFIRM,
    "lock_pc": CONFIRM,
    "sleep_pc": CONFIRM,
    "shutdown_pc": HIGH,
    "restart_pc": HIGH,
}

_ORDER = {LOW: 0, CONFIRM: 1, HIGH: 2}

# Afirmaciones aceptadas para CONFIRM (casuales) y para HIGH (estrictas).
AFFIRM = {
    "si", "claro", "dale", "hazlo", "confirmo", "confirmado", "adelante",
    "ok", "okay", "correcto", "afirmativo", "procede", "hagalo", "eso",
}
AFFIRM_STRICT = {"confirmo", "confirmado", "procede", "hazlo"}
NEGATE = {"no", "cancela", "cancelar", "negativo", "detente", "para", "nada"}
# Frases de freno de pánico (normalizadas, sin acentos).
PANIC = {"detente", "para todo", "cancela todo", "alto", "silencio total"}


def _norm(text: str) -> str:
    text = unicodedata.normalize("NFKD", (text or "").lower())
    text = text.encode("ascii", "ignore").decode("ascii")
    return " ".join(text.split())


def _tokens(text: str) -> set[str]:
    return {w.strip(".,!?¿¡") for w in _norm(text).split()}


def tier(action: str) -> str:
    """Tier de riesgo de una acción. Desconocida -> CONFIRM (fail-safe)."""
    return _TIERS.get(action, CONFIRM)


def plan_tier(names: Iterable[str]) -> str:
    """Tier de un plan = el máximo de los tiers de sus pasos."""
    best = LOW
    for n in names:
        t = tier(n)
        if _ORDER[t] > _ORDER[best]:
            best = t
    return best


def needs_confirm(t: str) -> bool:
    return t != LOW


def affirm_ok(text: str, t: str) -> bool:
    """¿El texto confirma? Para HIGH exige el set estricto."""
    allowed = AFFIRM_STRICT if t == HIGH else AFFIRM
    return bool(_tokens(text) & allowed)


def is_negate(text: str) -> bool:
    return bool(_tokens(text) & NEGATE)


def is_panic(text: str) -> bool:
    if not config.PANIC_ENABLED:
        return False
    padded = f" {_norm(text)} "
    return any(f" {p} " in padded for p in PANIC)


def confirm_prompt(t: str, desc: str) -> str:
    """Frase que NEO dice para pedir confirmación, según el tier."""
    if t == HIGH:
        return f"Voy a {desc}. Di 'confirmo' para hacerlo, Mr. C."
    return f"Voy a {desc}. ¿Lo hago, Mr. C?"
```

- [ ] **Step 4: Correr el test para verlo pasar**

Run: `.venv\Scripts\python.exe -m unittest tests.test_safety -v`
Expected: PASS (todos los casos de las clases de arriba)

- [ ] **Step 5: Commit**

```bash
git add safety.py tests/test_safety.py
git commit -m "safety: tiers de riesgo, afirmacion estricta, panico y prompt"
```

---

### Task 3: `safety.py` — auditoría redactada

**Files:**
- Modify: `safety.py`
- Modify: `tests/test_safety.py`
- Modify: `.gitignore`

- [ ] **Step 1: Añadir los tests de auditoría**

En `tests/test_safety.py`, añadir estos imports al principio (junto a los existentes):

```python
import tempfile

import config
```

Y añadir esta clase de test antes de `if __name__ == "__main__":`:

```python
class TestAudit(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.NamedTemporaryFile(suffix=".log", delete=False)
        self.tmp.close()
        self._orig_log = config.AUDIT_LOG
        self._orig_on = config.SECURITY_AUDIT
        config.AUDIT_LOG = self.tmp.name
        config.SECURITY_AUDIT = True
        safety.reset_audit_logger()

    def tearDown(self):
        config.AUDIT_LOG = self._orig_log
        config.SECURITY_AUDIT = self._orig_on
        safety.reset_audit_logger()
        os.unlink(self.tmp.name)

    def _read(self):
        with open(self.tmp.name, encoding="utf-8") as f:
            return f.read()

    def test_escribe_linea(self):
        safety.audit("EXEC", "open_app", safety.LOW,
                     confirmed=False, outcome="ok", args={"name": "Spotify"})
        contenido = self._read()
        self.assertIn("EXEC", contenido)
        self.assertIn("open_app", contenido)
        self.assertIn("Spotify", contenido)

    def test_redacta_type_text(self):
        safety.audit("EXEC", "type_text", safety.CONFIRM,
                     confirmed=True, outcome="ok", args={"text": "mi contraseña secreta"})
        contenido = self._read()
        self.assertNotIn("contraseña", contenido)
        self.assertNotIn("secreta", contenido)
        self.assertIn("chars>", contenido)

    def test_desactivado_no_escribe(self):
        config.SECURITY_AUDIT = False
        safety.reset_audit_logger()
        safety.audit("EXEC", "open_app", safety.LOW, args={"name": "x"})
        self.assertEqual(self._read(), "")
```

- [ ] **Step 2: Correr para verlo fallar**

Run: `.venv\Scripts\python.exe -m unittest tests.test_safety.TestAudit -v`
Expected: FAIL con `AttributeError: module 'safety' has no attribute 'reset_audit_logger'`

- [ ] **Step 3: Añadir la auditoría a `safety.py`**

Al final de `safety.py`, añadir:

```python


# ---------- auditoría ----------

from logging.handlers import RotatingFileHandler  # noqa: E402
from pathlib import Path  # noqa: E402

_AUDIT_LOGGER: logging.Logger | None = None


def reset_audit_logger() -> None:
    """Cierra y olvida el logger de auditoría (para tests / cambio de ruta)."""
    global _AUDIT_LOGGER
    if _AUDIT_LOGGER is not None:
        for h in list(_AUDIT_LOGGER.handlers):
            h.close()
            _AUDIT_LOGGER.removeHandler(h)
    _AUDIT_LOGGER = None


def _audit_logger() -> logging.Logger:
    global _AUDIT_LOGGER
    if _AUDIT_LOGGER is not None:
        return _AUDIT_LOGGER
    lg = logging.getLogger("neo.audit.file")
    lg.setLevel(logging.INFO)
    lg.propagate = False
    path = Path(config.AUDIT_LOG)
    path.parent.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(path, maxBytes=512_000, backupCount=3, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s | %(message)s", "%Y-%m-%d %H:%M:%S"))
    lg.addHandler(handler)
    _AUDIT_LOGGER = lg
    return lg


def _redact(action: str, args: dict | None) -> dict:
    args = dict(args or {})
    if action == "type_text" and "text" in args:
        args["text"] = f"<{len(str(args['text']))} chars>"
    return args


def audit(event: str, action: str, t: str | None = None, *,
          confirmed: bool | None = None, outcome: str = "", args: dict | None = None) -> None:
    """Escribe una línea de auditoría. Nunca rompe la acción si falla."""
    if not config.SECURITY_AUDIT:
        return
    try:
        t = t or tier(action)
        conf = "" if confirmed is None else f" | confirmed={'yes' if confirmed else 'no'}"
        line = f"{event} | {action} | {t}{conf} | {outcome} | {_redact(action, args)}"
        _audit_logger().info(line)
    except Exception:  # noqa: BLE001
        log.exception("Error escribiendo auditoría")
```

- [ ] **Step 4: Correr el test completo del módulo**

Run: `.venv\Scripts\python.exe -m unittest tests.test_safety -v`
Expected: PASS (incluye `TestAudit`)

- [ ] **Step 5: Ignorar `audit.log` en git**

Añadir una línea a `.gitignore` (verificar primero que no esté ya):

```
audit.log
```

- [ ] **Step 6: Commit**

```bash
git add safety.py tests/test_safety.py .gitignore
git commit -m "safety: auditoria redactada a audit.log"
```

---

### Task 4: `intents.py` — etiquetar cada Command con action + args

**Files:**
- Modify: `intents.py:14-26` (dataclass `Command`)
- Modify: `intents.py` (returns de acciones de pc_control)
- Modify: `tests/test_intents_memory.py` (añadir asserts de action)

**Contexto:** `Command` hoy tiene `mode`/`run`/`prompt`. Se añaden `action` y `args` para que `neo` clasifique el riesgo y audite. Las acciones internas (memoria/aprendizaje/visión) dejan `action=""` (no son control de PC → LOW, sin confirmación). Los tests existentes siguen verdes porque `mode` no cambia.

- [ ] **Step 1: Añadir los campos a la dataclass**

Reemplazar la dataclass `Command` (líneas 14-25) por:

```python
@dataclass
class Command:
    """Orden reconocida de forma determinista (sin LLM).

    - mode "do": se ejecuta ``run`` y se dice lo que devuelve.
    - mode "confirm": acción sensible; se dice ``prompt`` y se espera un "sí".

    ``action`` es el nombre canónico (p. ej. "open_app") para que la capa de
    seguridad clasifique el riesgo y audite; ``args`` son sus argumentos. Las
    órdenes internas (memoria/aprendizaje/visión) van con ``action=""``.
    """

    mode: str
    run: Callable[[], str]
    prompt: str = ""
    action: str = ""
    args: dict = field(default_factory=dict)
```

Y actualizar el import de la línea 5 para incluir `field`:

```python
from dataclasses import dataclass, field
```

- [ ] **Step 2: Poblar action+args en las órdenes de control de PC**

En `intents.parse`, actualizar los `return Command(...)` de las acciones de pc_control (dejar intactos los de memoria/aprendizaje/visión/recall):

Dictado (línea ~110):
```python
            return Command("do", lambda p=payload: pc.type_text(p),
                           action="type_text", args={"text": payload})
```

Abrir app (línea ~116):
```python
            return Command("do", lambda t=target: pc.open_app(t),
                           action="open_app", args={"name": target})
```

Cerrar app (línea ~122):
```python
            return Command("do", lambda t=target: pc.close_app(t),
                           action="close_app", args={"name": target})
```

Volumen por porcentaje (línea ~128):
```python
            return Command("do", lambda p=int(m.group(1)): pc.set_volume_percent(p),
                           action="set_volume_percent", args={"percent": int(m.group(1))})
```

Volumen silenciar (líneas ~130 y ~136):
```python
            return Command("do", lambda: pc.set_volume("silenciar"),
                           action="set_volume", args={"direction": "silenciar"})
```

Volumen subir (línea ~132):
```python
            return Command("do", lambda: pc.set_volume("subir"),
                           action="set_volume", args={"direction": "subir"})
```

Volumen bajar (línea ~134):
```python
            return Command("do", lambda: pc.set_volume("bajar"),
                           action="set_volume", args={"direction": "bajar"})
```

Multimedia siguiente (línea ~141):
```python
        return Command("do", lambda: pc.media_control("siguiente"),
                       action="media_control", args={"action": "siguiente"})
```

Multimedia anterior (línea ~144):
```python
        return Command("do", lambda: pc.media_control("anterior"),
                       action="media_control", args={"action": "anterior"})
```

Multimedia pausa (línea ~147):
```python
        return Command("do", lambda: pc.media_control("pausa"),
                       action="media_control", args={"action": "pausa"})
```

Multimedia play (línea ~150):
```python
        return Command("do", lambda: pc.media_control("play"),
                       action="media_control", args={"action": "play"})
```

Captura (línea ~161):
```python
        return Command("do", pc.take_screenshot, action="take_screenshot")
```

Sistema — apagar (línea ~165):
```python
        return Command("confirm", pc.shutdown_pc, "", action="shutdown_pc")
```

Sistema — reiniciar (línea ~167):
```python
        return Command("confirm", pc.restart_pc, "", action="restart_pc")
```

Sistema — suspender (línea ~169):
```python
        return Command("confirm", pc.sleep_pc, "", action="sleep_pc")
```

Sistema — bloquear (línea ~171):
```python
        return Command("confirm", pc.lock_pc, "", action="lock_pc")
```

> Nota: el texto del prompt de los 4 sistemas pasa a generarse en `neo` vía `safety.confirm_prompt` (con la frase de `agent.ACTIONS`), por eso aquí va `""`.

- [ ] **Step 3: Añadir asserts de action a los tests de intents**

En `tests/test_intents_memory.py`, dentro de `test_no_rompe_abrir_app`, añadir tras la línea `self.assertEqual(cmd.mode, "do")`:

```python
        self.assertEqual(cmd.action, "open_app")
        self.assertEqual(cmd.args, {"name": "Spotify"})
```

Y añadir un test nuevo en la misma clase:

```python
    def test_apagar_lleva_action(self) -> None:
        cmd = intents.parse("apaga la computadora")
        self.assertIsNotNone(cmd)
        self.assertEqual(cmd.mode, "confirm")
        self.assertEqual(cmd.action, "shutdown_pc")

    def test_memoria_sin_action(self) -> None:
        cmd = intents.parse("recuerda que vivo en Burunga")
        self.assertEqual(cmd.action, "")
```

- [ ] **Step 4: Correr los tests de intents**

Run: `.venv\Scripts\python.exe -m unittest tests.test_intents_memory -v`
Expected: PASS (los existentes + los 2 nuevos)

- [ ] **Step 5: Commit**

```bash
git add intents.py tests/test_intents_memory.py
git commit -m "intents: etiquetar Command con action y args para seguridad"
```

---

### Task 5: `agent.py` — tier del plan, resumen estricto y auditoría

**Files:**
- Modify: `agent.py` (clase `Plan`, líneas 102-127)
- Modify: `tests/test_agent.py`

- [ ] **Step 1: Escribir los tests nuevos de Plan**

En `tests/test_agent.py`, añadir al principio (junto a los imports):

```python
import safety
```

Y añadir esta clase antes de `if __name__ == "__main__":`:

```python
class TestPlanTier(unittest.TestCase):
    def test_low(self):
        plan = agent.Plan([agent.Step("open_app", {"name": "x"})])
        self.assertEqual(plan.tier(), safety.LOW)

    def test_hereda_high(self):
        plan = agent.Plan([
            agent.Step("open_app", {"name": "x"}),
            agent.Step("shutdown_pc", {}),
        ])
        self.assertEqual(plan.tier(), safety.HIGH)

    def test_summary_high_pide_confirmo(self):
        plan = agent.Plan([agent.Step("shutdown_pc", {})])
        s = plan.summary()
        self.assertIn("confirmo", s.lower())

    def test_summary_low_normal(self):
        plan = agent.Plan([agent.Step("open_app", {"name": "Spotify"})])
        s = plan.summary()
        self.assertIn("¿Lo hago", s)
        self.assertNotIn("confirmo", s.lower())
```

- [ ] **Step 2: Correr para verlo fallar**

Run: `.venv\Scripts\python.exe -m unittest tests.test_agent.TestPlanTier -v`
Expected: FAIL con `AttributeError: 'Plan' object has no attribute 'tier'`

- [ ] **Step 3: Modificar la clase `Plan`**

En `agent.py`, añadir el import al principio (junto a `import learning`):

```python
import safety
```

Reemplazar la clase `Plan` (líneas 102-127) por:

```python
@dataclass
class Plan:
    steps: list[Step]

    def tier(self) -> str:
        return safety.plan_tier([s.name for s in self.steps])

    def summary(self) -> str:
        phrases = [
            ACTIONS[s.name]["phrase"](s.args) for s in self.steps if s.name in ACTIONS
        ]
        if not phrases:
            return ""
        if self.tier() == safety.HIGH:
            return f"Voy a {_join_es(phrases)}. Di 'confirmo' para hacerlo, Mr. C."
        return f"Voy a {_join_es(phrases)}. ¿Lo hago, Mr. C?"

    def execute(self) -> str:
        done: list[str] = []
        for s in self.steps:
            spec = ACTIONS.get(s.name)
            if spec is None:
                continue
            try:
                spec["run"](s.args)
                safety.audit("EXEC", s.name, confirmed=True, outcome="ok", args=s.args)
                done.append(spec["phrase"](s.args))
            except Exception as exc:  # noqa: BLE001
                safety.audit("EXEC", s.name, confirmed=True, outcome=f"error: {exc}", args=s.args)
                done.append(f"no pude {spec['phrase'](s.args)} ({exc})")
        if not done:
            return "No había nada que hacer, Mr. C."
        return "Listo: " + _join_es(done) + "."
```

- [ ] **Step 4: Correr todos los tests del agente**

Run: `.venv\Scripts\python.exe -m unittest tests.test_agent -v`
Expected: PASS (los existentes de `TestPlan` + `TestPlanTier`)

- [ ] **Step 5: Commit**

```bash
git add agent.py tests/test_agent.py
git commit -m "agent: tier del plan, resumen estricto HIGH y auditoria de pasos"
```

---

### Task 6: `neo.py` — pánico, confirmación por tier y auditoría

**Files:**
- Modify: `neo.py` (estado en `__init__`, `_handle_utterance`, `_run_command`, `_classic`, `_agent`, `_answer_confirmation`)

**Contexto:** `neo.py` es GUI/hilos y no se testea con unittest; se edita con cuidado y se valida con el smoke import de `selftest.py` (Task 7) y la prueba en vivo de Mr. C. Toda la lógica de decisión vive en `safety`/`agent` (sí testeados).

- [ ] **Step 1: Importar safety y guardar el tier pendiente**

En `neo.py`, añadir junto a los imports (tras `import logsetup`):

```python
import safety
```

En `NeoApp.__init__`, tras la línea `self.pending_plan: agent.Plan | None = None` (línea 69), añadir:

```python
        self.pending_tier: str = safety.CONFIRM
        self._pending_action_name: str = ""
        self._pending_args: dict = {}
```

- [ ] **Step 2: Chequear pánico al inicio del turno**

En `_handle_utterance`, tras `directed, command = self._resolve(text)` y el `if not directed: return` (líneas 205-207), añadir ANTES del `self.events.put(("user", ...))`:

```python
        if config.PANIC_ENABLED and safety.is_panic(command or text):
            self.events.put(("user", command or text))
            self.pending_action = None
            self.pending_plan = None
            safety.audit("PANIC", "panic", safety.HIGH, outcome="abortado")
            msg = "Cancelado, Mr. C. Aquí me detengo."
            self.events.put(("neo", msg))
            self._speak(msg)
            self.active_until = time.monotonic() + config.FOLLOWUP_SECONDS
            return
```

- [ ] **Step 3: Confirmación por tier en `_run_command`**

Reemplazar `_run_command` (líneas 229-245) por:

```python
    def _run_command(self, command: str) -> str:
        """Resuelve un turno y devuelve la respuesta hablada.

        Deja en ``pending_action``/``pending_plan`` lo que quede esperando un "sí".
        """
        if not config.AGENT_ENABLED:
            return self._classic(command)

        # Órdenes simples → regex (instantáneo). Lo compuesto/objetivo → agente.
        if not agent.looks_compound(command):
            cmd = intents.parse(command)
            if cmd is not None:
                return self._dispatch_command(cmd)
        return self._agent(command)

    def _dispatch_command(self, cmd: intents.Command) -> str:
        """Aplica la política de seguridad a un Command de intents."""
        t = safety.tier(cmd.action) if cmd.action else safety.LOW
        if safety.needs_confirm(t):
            self.pending_action = cmd.run
            self.pending_tier = t
            self._pending_action_name = cmd.action
            self._pending_args = cmd.args
            desc = agent.ACTIONS[cmd.action]["phrase"](cmd.args) \
                if cmd.action in agent.ACTIONS else "esa acción"
            return safety.confirm_prompt(t, desc)
        result = cmd.run()
        if cmd.action:
            safety.audit("EXEC", cmd.action, t, confirmed=False, outcome="ok", args=cmd.args)
        return result
```

- [ ] **Step 4: Misma política en `_classic`**

Reemplazar `_classic` (líneas 247-258) por:

```python
    def _classic(self, command: str) -> str:
        assert self.brain
        cmd = intents.parse(command)
        if cmd is not None:
            return self._dispatch_command(cmd)
        reply = self.brain.ask(command)
        if self.brain.pending is not None:
            self.pending_action = self.brain.pending[0]
            self.pending_tier = safety.CONFIRM
        return reply
```

- [ ] **Step 5: Guardar el tier del plan en `_agent`**

Reemplazar `_agent` (líneas 260-267) por:

```python
    def _agent(self, command: str) -> str:
        assert self.brain
        result = agent.propose(self.brain, command)
        if result.plan is not None:
            self.pending_plan = result.plan
            self.pending_tier = result.plan.tier()
            self._pending_request = command  # para registrar la experiencia con el sí/no
            return result.plan.summary()
        return result.speech or "¿Me lo repites, Mr. C?"
```

- [ ] **Step 6: Afirmación estricta y auditoría en `_answer_confirmation`**

Reemplazar `_answer_confirmation` (líneas 273-311) por:

```python
    def _answer_confirmation(self, text: str) -> bool:
        """Resuelve un sí/no pendiente. Devuelve True si ya gestionó el turno."""
        if safety.affirm_ok(text, self.pending_tier):
            if self.pending_plan is not None:
                plan = self.pending_plan
                request = self._pending_request
                self.pending_plan = None
                outcome = "ok"
                try:
                    result = plan.execute()
                except Exception as exc:  # noqa: BLE001
                    result = f"No pude completar el plan: {exc}"
                    outcome = "failed"
                learning.record(request, self._plan_steps(plan), outcome)
            else:
                action = self.pending_action
                name = self._pending_action_name
                args = self._pending_args
                self.pending_action = None
                outcome = "ok"
                try:
                    result = action()
                except Exception as exc:  # noqa: BLE001
                    result = f"No pude completar la acción: {exc}"
                    outcome = f"error: {exc}"
                if name:
                    safety.audit("EXEC", name, self.pending_tier,
                                 confirmed=True, outcome=outcome, args=args)
            self.events.put(("neo", result))
            self._speak(result)
            self.active_until = time.monotonic() + config.FOLLOWUP_SECONDS
            return True
        if safety.is_negate(text):
            if self.pending_plan is not None:
                learning.record(
                    self._pending_request, self._plan_steps(self.pending_plan), "rejected"
                )
            else:
                safety.audit("REJECT", self._pending_action_name or "accion",
                             self.pending_tier, confirmed=False, outcome="rechazado")
            self.pending_action = None
            self.pending_plan = None
            msg = "Entendido, Mr. C. Lo dejo así."
            self.events.put(("neo", msg))
            self._speak(msg)
            self.active_until = time.monotonic() + config.FOLLOWUP_SECONDS
            return True
        return False
```

- [ ] **Step 7: Quitar los sets de afirmación viejos (ya viven en safety)**

Borrar de `neo.py` las definiciones `_AFFIRM = {...}` y `_NEGATE = {...}` (líneas 45-49). Verificar con grep que no queden usos:

Run: `.venv\Scripts\python.exe -c "import re,io; s=open('neo.py',encoding='utf-8').read(); print('_AFFIRM' in s, '_NEGATE' in s)"`
Expected: `False False`

- [ ] **Step 8: Smoke import de neo (sin abrir GUI)**

Run: `.venv\Scripts\python.exe -c "import neo; print('neo import OK')"`
Expected: `neo import OK` (puede tardar; importa Tkinter/numpy pero no abre ventana)

- [ ] **Step 9: Commit**

```bash
git add neo.py
git commit -m "neo: panico, confirmacion por tier y auditoria de acciones"
```

---

### Task 7: `selftest.py` — sección de seguridad

**Files:**
- Modify: `selftest.py`
- Modify: `.env.example`

- [ ] **Step 1: Leer `selftest.py` para ver su estructura**

Run: `.venv\Scripts\python.exe -c "print(open('selftest.py',encoding='utf-8').read()[:2000])"`
Expected: ver cómo imprime las secciones (`=== ... ===`) y los `[OK]`/`[WARN]` para imitar el estilo.

- [ ] **Step 2: Añadir una función de chequeo de seguridad**

En `selftest.py`, añadir una función que imite el patrón de las demás secciones (ajustar el nombre del helper de impresión `ok`/`warn` al que ya use el archivo; aquí se asume `ok(label, cond)` como en las otras secciones):

```python
def check_seguridad():
    import safety
    print("\n=== Seguridad (tiers, panico, auditoria) ===")
    ok("apagar es HIGH", safety.tier("shutdown_pc") == safety.HIGH)
    ok("accion desconocida -> CONFIRM (fail-safe)",
       safety.tier("loquesea") == safety.CONFIRM)
    ok("HIGH rechaza un 'si' casual", not safety.affirm_ok("sí", safety.HIGH))
    ok("HIGH acepta 'confirmo'", safety.affirm_ok("confirmo", safety.HIGH))
    ok("plan con apagar hereda HIGH",
       safety.plan_tier(["open_app", "shutdown_pc"]) == safety.HIGH)
    ok("'neo detente' es panico", safety.is_panic("neo detente"))

    import tempfile, config
    tmp = tempfile.NamedTemporaryFile(suffix=".log", delete=False)
    tmp.close()
    orig = config.AUDIT_LOG
    config.AUDIT_LOG = tmp.name
    config.SECURITY_AUDIT = True
    safety.reset_audit_logger()
    safety.audit("EXEC", "type_text", safety.CONFIRM,
                 confirmed=True, outcome="ok", args={"text": "secreto12345"})
    contenido = open(tmp.name, encoding="utf-8").read()
    safety.reset_audit_logger()
    config.AUDIT_LOG = orig
    os.unlink(tmp.name)
    ok("auditoria escribe linea", "type_text" in contenido)
    ok("auditoria redacta el texto", "secreto12345" not in contenido and "chars>" in contenido)
```

Y añadir la llamada `check_seguridad()` en el cuerpo principal de `selftest.py`, junto a las demás secciones (p. ej. después de `check_aprendizaje()` o equivalente). Si el helper de impresión no se llama `ok`, adaptar a la firma real (revisar el output del Step 1).

- [ ] **Step 3: Documentar los flags en `.env.example`**

Añadir a `.env.example` (cerca del bloque de LEARNING):

```
# Seguridad (Fase 9): auditoria de acciones + freno de panico por voz
SECURITY_AUDIT=1
# AUDIT_LOG=  # por defecto: <carpeta de neo>/audit.log
PANIC_ENABLED=1
```

- [ ] **Step 4: Correr el selftest completo**

Run: `.venv\Scripts\python.exe selftest.py`
Expected: la nueva sección "Seguridad" en `[OK]`; el resto igual que antes (visión sigue en `[WARN]` si moondream no está). Sin `[FAIL]`.

- [ ] **Step 5: Commit**

```bash
git add selftest.py .env.example
git commit -m "selftest: seccion de seguridad y flags en env.example"
```

---

### Task 8: Validación final y documentación

**Files:**
- Modify: `README.md` (sección de seguridad/flags)

- [ ] **Step 1: Correr toda la suite headless**

Run: `.venv\Scripts\python.exe -m unittest discover -s tests -v`
Expected: PASS en todo (los 49 previos + los nuevos de safety/agent/intents). Sin fallos.

- [ ] **Step 2: Correr el selftest contra el entorno real**

Run: `.venv\Scripts\python.exe selftest.py`
Expected: `RESULTADO: sin fallos críticos`. Sección Seguridad en verde.

- [ ] **Step 3: Documentar en README**

Añadir a `README.md` una breve sección "Seguridad" describiendo: tiers (LOW/CONFIRM/HIGH), que apagar/reiniciar exigen decir "confirmo", el `audit.log` (con `type_text` redactado) y el freno de pánico ("Neo, detente"). Mencionar los flags `SECURITY_AUDIT`, `PANIC_ENABLED`, `AUDIT_LOG`.

- [ ] **Step 4: Commit**

```bash
git add README.md
git commit -m "docs: seccion de seguridad en el README"
```

- [ ] **Step 5: Verificar el estado de git**

Run: `git -C C:\Proyectos\neo log --oneline -9`
Expected: ver los commits de las Tasks 1-8 sobre el spec `7dcd83c`.

---

## Notas operativas

- **Guard de git:** el entorno bloquea `git commit` si el mensaje lleva " / " (lo lee como ruta). Todos los mensajes de arriba van sin barras.
- **LF→CRLF:** los warnings de fin de línea son inofensivos.
- **Prueba en vivo (solo Mr. C):** tras implementar, validar por voz: "Neo, apaga la PC" debe pedir "di 'confirmo'" y NO ejecutarse con un "sí" suelto; un plan compuesto con paso destructivo debe heredar HIGH; "Neo, detente" en la ventana de confirmación cancela; revisar que `audit.log` registre las acciones. Log de depuración: `C:\Proyectos\neo\neo.log`.
