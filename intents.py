from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from typing import Callable

import learning
import memory
import pc_control as pc
import vision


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


def _norm(text: str) -> str:
    text = unicodedata.normalize("NFKD", text.lower())
    text = text.encode("ascii", "ignore").decode("ascii")
    return " ".join(text.split())


_FILLER = {
    "el", "la", "los", "las", "un", "una", "mi", "mis", "me", "porfa",
    "app", "aplicacion", "programa", "ventana", "por", "favor", "porfavor",
    "ya", "ahora", "pues", "de",
}

_OPEN_VERBS = ("abreme", "abre", "abrir", "inicia", "iniciar", "lanza", "lanzar",
               "ejecuta", "ejecutar", "arranca", "arrancar", "pon", "ponme")
_CLOSE_VERBS = ("cierra", "cerrar", "mata", "matar", "termina", "terminar", "quita")
_DICTATE_VERBS = ("escribe", "escribir", "dicta", "dictar", "teclea", "teclear", "anota")


def _clean_target(words: list[str]) -> str:
    return " ".join(w for w in words if w not in _FILLER).strip()


def parse(text: str) -> Command | None:
    raw = text.strip()
    n = _norm(raw)
    if not n:
        return None
    words = n.split()
    raw_words = raw.split()
    first = words[0]

    # --- aprendizaje: enseñar un alias ("cuando diga X abre Y") ---
    m = re.match(
        r"\s*cuando\s+diga\s+(.+?)\s+(?:abre|abres|abrir|inicia|lanza)\s+(.+)",
        raw, re.IGNORECASE,
    )
    if m:
        phrase, target = m.group(1).strip(), m.group(2).strip()
        if phrase and target:
            return Command("do", lambda p=phrase, t=target: learning.add_alias(p, t))

    # --- aprendizaje: olvidar un alias (antes del "olvida" de memoria) ---
    if first in ("olvida", "olvidate", "olvidame") and "alias" in words:
        idx = words.index("alias")
        phrase = " ".join(raw_words[idx + 1:]).strip()
        if phrase:
            return Command("do", lambda p=phrase: learning.forget_alias(p))

    # --- memoria: guardar un hecho (preserva tildes/mayúsculas del original) ---
    if first in ("recuerda", "recuerdame", "memoriza", "recordar") and len(words) > 1:
        rest = raw_words[1:]
        if rest and _norm(rest[0]) == "que":
            rest = rest[1:]
        payload = " ".join(rest).strip()
        if payload:
            return Command("do", lambda p=payload: memory.remember(p))
    if first == "ten" and len(words) > 2 and words[1] in ("presente", "en"):
        drop = 3 if words[1] == "en" else 2  # "ten en cuenta" / "ten presente"
        rest = raw_words[drop:]
        if rest and _norm(rest[0]) == "que":
            rest = rest[1:]
        payload = " ".join(rest).strip()
        if payload:
            return Command("do", lambda p=payload: memory.remember(p))

    # --- memoria: olvidar ---
    if first in ("olvida", "olvidate", "olvidame") and len(words) > 1:
        rest = raw_words[1:]
        while rest and _norm(rest[0]) in ("lo", "de", "que"):
            rest = rest[1:]
        query = " ".join(rest).strip()
        if query:
            return Command("do", lambda q=query: memory.forget(q))

    # --- memoria: consultar ---
    if re.search(r"\bque (recuerdas|sabes)\b", n) or "tienes en memoria" in n:
        return Command("do", memory.recall)

    # --- dictado (preserva el texto original) ---
    for verb in _DICTATE_VERBS:
        m = re.match(rf"\s*{verb}\b[:,]?\s*(.+)", raw, re.IGNORECASE)
        if m:
            payload = m.group(1).strip()
            return Command("do", lambda p=payload: pc.type_text(p),
                           action="type_text", args={"text": payload})

    # --- abrir app ---
    if first in _OPEN_VERBS and len(words) > 1:
        target = _clean_target(words[1:])
        if target:
            return Command("do", lambda t=target: pc.open_app(t),
                           action="open_app", args={"name": target})

    # --- cerrar app ---
    if first in _CLOSE_VERBS and len(words) > 1:
        target = _clean_target(words[1:])
        if target:
            return Command("do", lambda t=target: pc.close_app(t),
                           action="close_app", args={"name": target})

    # --- volumen ---
    if "volumen" in n or "sonido" in n:
        m = re.search(r"\b(\d{1,3})\b", n)
        if m and any(w in n for w in ("al", " a ", "en", "pon", "ponlo", "ajusta", "deja", "ciento")):
            return Command("do", lambda p=int(m.group(1)): pc.set_volume_percent(p),
                           action="set_volume_percent", args={"percent": int(m.group(1))})
        if any(w in n for w in ("silencia", "silencio", "mutea", "mute", "mutealo")):
            return Command("do", lambda: pc.set_volume("silenciar"),
                           action="set_volume", args={"direction": "silenciar"})
        if any(w in n for w in ("sube", "subir", "aumenta", "mas", "arriba")):
            return Command("do", lambda: pc.set_volume("subir"),
                           action="set_volume", args={"direction": "subir"})
        if any(w in n for w in ("baja", "bajar", "reduce", "menos", "abajo")):
            return Command("do", lambda: pc.set_volume("bajar"),
                           action="set_volume", args={"direction": "bajar"})
    if first in ("silencia", "silencio", "mutea", "muteate"):
        return Command("do", lambda: pc.set_volume("silenciar"),
                       action="set_volume", args={"direction": "silenciar"})

    # --- multimedia ---
    if re.search(r"\b(siguiente|proxima|pasa|cambia)\b.*\b(cancion|tema|musica|pista)\b", n) \
            or "siguiente cancion" in n:
        return Command("do", lambda: pc.media_control("siguiente"),
                       action="media_control", args={"action": "siguiente"})
    if n in ("anterior", "cancion anterior", "tema anterior") \
            or re.search(r"\b(anterior|previa|regresa)\b.*\b(cancion|tema|musica|pista)\b", n):
        return Command("do", lambda: pc.media_control("anterior"),
                       action="media_control", args={"action": "anterior"})
    if any(p in n for p in ("pausa la musica", "pausa la cancion", "deten la musica",
                            "para la musica", "pausa")):
        return Command("do", lambda: pc.media_control("pausa"),
                       action="media_control", args={"action": "pausa"})
    if any(p in n for p in ("reproduce la musica", "reanuda", "pon la musica",
                            "continua la musica", "play")):
        return Command("do", lambda: pc.media_control("play"),
                       action="media_control", args={"action": "play"})

    # --- visión: leer/describir la pantalla (pasa la pregunta completa al VLM) ---
    if (
        "pantalla" in n
        and any(w in n for w in ("que", "lee", "describe", "mira", "ves", "hay", "muestra", "dice"))
    ) or re.search(r"\bque (ves|estas viendo|estoy viendo)\b", n):
        return Command("do", lambda q=raw: vision.look(q))

    # --- captura de pantalla ---
    if any(p in n for p in ("captura", "screenshot", "pantallazo", "captura de pantalla")):
        return Command("do", pc.take_screenshot, action="take_screenshot")

    # --- sistema (sensibles: requieren confirmación) ---
    if re.search(r"\bapag", n) and not re.search(r"\bapag\w* (la )?(luz|pantalla|monitor)", n):
        return Command("confirm", pc.shutdown_pc, action="shutdown_pc")
    if re.search(r"\breinici", n):
        return Command("confirm", pc.restart_pc, action="restart_pc")
    if re.search(r"\b(suspende|suspender|duerme|hiberna)\b", n):
        return Command("confirm", pc.sleep_pc, action="sleep_pc")
    if re.search(r"\bbloque", n) and any(w in n for w in ("pc", "sesion", "pantalla", "computadora", "equipo")):
        return Command("confirm", pc.lock_pc, action="lock_pc")

    return None
