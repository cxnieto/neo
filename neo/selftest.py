"""Autodiagnóstico de NEO contra el entorno REAL (sin micrófono ni GUI).

Verifica lo que los tests unitarios no pueden: que Ollama responde, que el qwen
emite tool-calls correctas en modo agente, que Piper está, y que el ruteo de
intents funciona. NO ejecuta acciones (no abre apps ni cambia volumen) ni
reproduce audio. Usa bases de datos temporales para no tocar tu memoria real.

Uso (desde la raíz del proyecto):
    .venv\\Scripts\\python.exe -m neo.selftest
"""
from __future__ import annotations

import os
import tempfile
from pathlib import Path

# DBs temporales ANTES de importar config (así no toca memory.db / learning.db reales).
_tmp = tempfile.mkdtemp(prefix="neo_selftest_")
os.environ["MEMORY_DB"] = str(Path(_tmp) / "memory.db")
os.environ["LEARNING_DB"] = str(Path(_tmp) / "learning.db")
os.environ["CONVERSATION_DB"] = str(Path(_tmp) / "conversation.db")
os.environ["NEO_DB"] = str(Path(_tmp) / "neo.db")
os.environ["METRICS_ENABLED"] = "0"
os.environ["MEMORY_ENABLED"] = "1"
os.environ["LEARNING_ENABLED"] = "1"

from neo import logsetup

logsetup.configure()

from neo import config
from neo.brain import intents, persona
from neo.memory import facts as memory
from neo.memory import learning
from neo.paths import DATA_DIR

OK, WARN, FAIL = "[OK]  ", "[WARN]", "[FALLO]"
_fails = 0


def check(cond: bool, ok_msg: str, fail_msg: str, *, warn: bool = False) -> None:
    global _fails
    if cond:
        print(f"{OK}{ok_msg}")
    elif warn:
        print(f"{WARN} {fail_msg}")
    else:
        print(f"{FAIL} {fail_msg}")
        _fails += 1


def section(title: str) -> None:
    print(f"\n=== {title} ===")


# ---------------------------------------------------------------- personalidad
section("Personalidad")
sp = persona.system_prompt()
ap = persona.agent_prompt()
check("NEO" in sp and "Mr. C" in sp, "system_prompt arma persona", "system_prompt vacío/incompleto")
check("herramientas" in ap, "agent_prompt menciona herramientas", "agent_prompt no menciona herramientas")

# ----------------------------------------------------------------- memoria
section("Memoria")
memory.remember("mi color favorito es el azul")
block = memory.prompt_block()
check("azul" in block, "guarda y recupera un hecho", "no recuperó el hecho guardado")
check("azul" in memory.recall(), "recall lee el hecho", "recall no lee el hecho")

# ---------------------------------------------------------------- aprendizaje
section("Aprendizaje")
learning.add_alias("el navegador", "Brave")
check(learning.resolve_alias("navegador") == "Brave", "alias se guarda y resuelve", "alias no resuelve")
learning.record("pon música para concentrarme",
                [{"name": "open_app", "args": {"name": "spotify"}},
                 {"name": "media_control", "args": {"action": "play"}}], "ok")
hints = learning.hints_for("ponme algo para concentrarme")
check("spotify" in hints, "hints_for devuelve la experiencia aprobada", "hints_for no recuperó la experiencia")

# ---------------------------------------------------------------- ruteo intents
section("Ruteo de intents (sin ejecutar acciones)")
casos = {
    "recuerda que tengo perro": "memoria",
    "cuando diga el navegador abre Brave": "alias",
    "sube el volumen": "regla simple",
    "qué recuerdas de mí": "consulta memoria",
}
for frase, etiqueta in casos.items():
    cmd = intents.parse(frase)
    check(cmd is not None, f"'{frase}' -> intent ({etiqueta})", f"'{frase}' no fue reconocido")

from neo.brain import agent as _agent

check(_agent.looks_compound("abre Spotify y baja el volumen"),
      "heurístico de orden compuesta detecta el 'y'", "el heurístico de compuesta falló")

# ---------------------------------------------------------------- cerebro real
section("Cerebro / agente (Ollama REAL — puede tardar en cargar el modelo)")
try:
    from neo.brain.llm import Brain

    brain = Brain()
    print(f"{OK}Backend del cerebro: {brain.describe()}")
    if brain._ollama is not None:
        modelos = {m.model for m in brain._ollama.list().models}
        check(config.OLLAMA_MODEL in modelos, f"Ollama tiene {config.OLLAMA_MODEL}",
              f"Ollama no tiene {config.OLLAMA_MODEL}. Instalados: {sorted(modelos) or 'ninguno'}. "
              f"Ejecuta: ollama pull {config.OLLAMA_MODEL}")

    # 1) Conversación: NO debe emitir tool-calls.
    txt, calls = brain.propose_raw("hola, ¿cómo estás?")
    check(len(calls) == 0, f"charla sin tool-calls (dijo: {txt[:60]!r})",
          f"charla disparó tool-calls inesperadas: {calls}", warn=True)

    # 2) Orden compuesta: DEBE emitir tool-calls (open_app + volumen).
    txt, calls = brain.propose_raw("abre el bloc de notas y baja el volumen a la mitad")
    nombres = [c["name"] for c in calls]
    print(f"      tool-calls del modelo: {nombres}")
    check("open_app" in nombres, "el agente pide open_app", "el agente NO pidió open_app", warn=True)
    check(any("volume" in n for n in nombres), "el agente pide ajustar volumen",
          "el agente NO pidió volumen", warn=True)

    # 3) Streaming: cuánto tarda la primera frase frente a la respuesta completa.
    import time

    t0 = time.perf_counter()
    frases = brain.ask_stream("Cuéntame en tres frases qué puedes hacer por mí.")
    primera = next(frases, "")
    t_first = (time.perf_counter() - t0) * 1000
    resto = list(frases)
    t_all = (time.perf_counter() - t0) * 1000
    check(bool(primera), f"streaming: 1.ª frase en {t_first:.0f} ms, respuesta completa en {t_all:.0f} ms "
          f"({1 + len(resto)} frases)", "el streaming no devolvió frases", warn=True)
except Exception as exc:  # noqa: BLE001
    print(f"{WARN} No pude probar el cerebro (¿Ollama apagado?): {exc}")

# ---------------------------------------------------------------- visión (VLM)
section("Visión (moondream — si está descargado)")
try:
    from neo.system import vision

    respuesta = vision.look("describe brevemente la pantalla")
    if "no tengo visión instalada" in respuesta.lower():
        print(f"{WARN} VLM no descargado. Para activar visión: ollama pull {config.VISION_MODEL}")
    else:
        check(bool(respuesta.strip()), f"el VLM respondió: {respuesta[:70]!r}", "el VLM no respondió", warn=True)
except Exception as exc:  # noqa: BLE001
    print(f"{WARN} No pude probar la visión: {exc}")

# ---------------------------------------------------------------- voz (Piper)
section("Voz (Piper) — sintetiza sin reproducir audio")
missing = [p for p in (config.PIPER_EXE, config.PIPER_VOICE, config.PIPER_VOICE + ".json") if not Path(p).exists()]
piper_ok = not missing
check(piper_ok, "Piper y la voz presentes", f"falta {', '.join(missing)}; corre: python -m neo --setup", warn=True)
if piper_ok:
    import time

    from neo.audio.tts import PiperProcess

    piper = PiperProcess(Path(config.PIPER_EXE), Path(config.PIPER_VOICE))
    try:
        piper.start()
        tiempos = []
        for frase in ("Hola, Mr. C.", "Esta es la segunda frase, ya con el modelo cargado."):
            t0 = time.perf_counter()
            pcm, rate = piper.synth(frase)
            tiempos.append((time.perf_counter() - t0) * 1000)
        check(pcm.size > 0, f"Piper persistente sintetiza ({rate} Hz): {tiempos[0]:.0f} ms y "
              f"{tiempos[1]:.0f} ms, mismo proceso", "Piper persistente no devolvió audio")
    except Exception as exc:  # noqa: BLE001
        check(False, "", f"Piper persistente falló ({exc}); NEO usará un proceso por frase", warn=True)
    finally:
        piper.close()

# ---------------------------------------------------------------- seguridad
section("Seguridad (tiers, pánico, auditoría)")
from neo import safety

check(safety.tier("shutdown_pc") == safety.HIGH, "apagar es HIGH", "apagar no es HIGH")
check(safety.tier("loquesea") == safety.CONFIRM,
      "acción desconocida -> CONFIRM (fail-safe)", "el fail-safe no es CONFIRM")
check(not safety.affirm_ok("sí", safety.HIGH),
      "HIGH rechaza un 'sí' casual", "HIGH aceptó un 'sí' casual")
check(safety.affirm_ok("confirmo", safety.HIGH),
      "HIGH acepta 'confirmo'", "HIGH no aceptó 'confirmo'")
check(safety.plan_tier(["open_app", "shutdown_pc"]) == safety.HIGH,
      "plan con apagar hereda HIGH", "el plan no heredó HIGH")
check(safety.is_panic("neo detente"), "'neo detente' es pánico", "no reconoció el pánico")

_audit_tmp = tempfile.NamedTemporaryFile(suffix=".log", delete=False)
_audit_tmp.close()
config.AUDIT_LOG = _audit_tmp.name
config.SECURITY_AUDIT = True
safety.reset_audit_logger()
safety.audit("EXEC", "type_text", safety.CONFIRM,
             confirmed=True, outcome="ok", args={"text": "secreto12345"})
_audit_content = open(_audit_tmp.name, encoding="utf-8").read()
safety.reset_audit_logger()
os.unlink(_audit_tmp.name)
check("type_text" in _audit_content, "auditoría escribe línea", "la auditoría no escribió")
check("secreto12345" not in _audit_content and "chars>" in _audit_content,
      "auditoría redacta el texto", "la auditoría NO redactó el texto sensible")

# ---------------------------------------------------------------- resumen
print("\n" + "=" * 50)
if _fails == 0:
    print("RESULTADO: sin fallos críticos. Revisa los [WARN] arriba.")
else:
    print(f"RESULTADO: {_fails} fallo(s) crítico(s). Revisa los [FALLO] arriba.")
print(f"Log detallado en: {DATA_DIR / logsetup.LOG_NAME}")
print("(DBs temporales del test:", _tmp, ")")
