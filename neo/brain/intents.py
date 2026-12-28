from __future__ import annotations

import datetime
import re
from collections.abc import Callable
from dataclasses import dataclass, field

from neo.memory import facts as memory
from neo.memory import learning, reminders
from neo.system import nodo, vision, web
from neo.system import pc_control as pc
from neo.text import digits, normalize, strip_courtesy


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
    tier: str = ""  # solo si el riesgo depende de lo que lleva dentro (una rutina)


_FILLER = {
    "el", "la", "los", "las", "un", "una", "mi", "mis", "me", "porfa",
    "app", "aplicacion", "programa", "ventana", "por", "favor", "porfavor",
    "ya", "ahora", "pues", "de",
}

_OPEN_VERBS = ("abreme", "abre", "abrir", "inicia", "iniciar", "lanza", "lanzar",
               "ejecuta", "ejecutar", "arranca", "arrancar", "pon", "ponme")
_CLOSE_VERBS = ("cierra", "cerrar", "mata", "matar", "termina", "terminar", "quita")
_DICTATE_VERBS = ("escribe", "escribir", "dicta", "dictar", "teclea", "teclear", "anota")


# "¿Cómo se apaga un incendio?" pregunta; no ordena. Corta antes de las reglas que actúan.
_QUESTION = re.compile(r"[¿ ]*(como|por que|cual(es)?|quien|cuant[oa]s?|que (es|son|significa)|explica\w*|cuentame)\b")
_PC = r"(la |el |mi |este |esta )*(pc|compu|computadora|equipo|ordenador|laptop|portatil|sistema|maquina)"
_MUSIC = r"(la |esa |esta )*(musica|cancion|reproduccion|playlist)"


_DOT = re.compile(r"\s+punto\s+(com|net|org|edu|gob|es|pa|io|dev)\b", re.IGNORECASE)
_PUNCTUATION = re.compile(r"[?!,;:]|\.(?=[\s.]|$)")
# "Pon" y "quita" también sirven para esto; no son nombres de aplicación.
_NOT_AN_APP = re.compile(r"\b(volumen|sonido|musica|cancion|pista|tema|audio|texto|alarma|despertador|temporizador|"
                         r"pausa|pc|compu|computadora|pantalla|modo)\b")


def is_question(text: str) -> bool:
    return bool(_QUESTION.match(normalize(text)))


def _clean_target(words: list[str]) -> str:
    return " ".join(w for w in words if w not in _FILLER).strip()


_DIAS = ("lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo")
_MESES = ("enero", "febrero", "marzo", "abril", "mayo", "junio", "julio",
          "agosto", "septiembre", "octubre", "noviembre", "diciembre")


def _now_time() -> str:
    now = datetime.datetime.now()
    return f"Son las {now.hour:02d}:{now.minute:02d}."


def _now_date() -> str:
    now = datetime.datetime.now()
    return f"Hoy es {_DIAS[now.weekday()]} {now.day} de {_MESES[now.month - 1]} de {now.year}."


def parse(text: str) -> Command | None:
    # Lo que se dicta o se recuerda conserva su final ("escribe muchas gracias").
    raw = _DOT.sub(r".\1", strip_courtesy(text, end=False))
    # Whisper puntúa: sin esto, "muestra el escritorio." no es "muestra el escritorio".
    n = " ".join(_PUNCTUATION.sub(" ", normalize(strip_courtesy(raw))).split())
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

    # --- recordatorio con hora ("recuérdame en 10 minutos X"): antes que memoria ---
    if first in ("recuerda", "recuerdame", "recordar", "avisame") \
            and re.search(r"\ben\s+\d+\s+(segundos?|minutos?|horas?)\b", digits(n)):
        return Command("do", lambda r=raw: reminders.schedule_from_voice(r))

    # --- memoria: guardar un hecho (preserva tildes/mayúsculas del original) ---
    if first in ("recuerda", "recuerdame", "memoriza", "recordar") and len(words) > 1:
        rest = raw_words[1:]
        if rest and normalize(rest[0]) == "que":
            rest = rest[1:]
        payload = " ".join(rest).strip()
        if payload:
            return Command("do", lambda p=payload: memory.remember(p))
    if first == "ten" and len(words) > 2 and words[1] in ("presente", "en"):
        drop = 3 if words[1] == "en" else 2  # "ten en cuenta" / "ten presente"
        rest = raw_words[drop:]
        if rest and normalize(rest[0]) == "que":
            rest = rest[1:]
        payload = " ".join(rest).strip()
        if payload:
            return Command("do", lambda p=payload: memory.remember(p))

    # --- memoria: olvidar ---
    if first in ("olvida", "olvidate", "olvidame") and len(words) > 1:
        rest = raw_words[1:]
        while rest and normalize(rest[0]) in ("lo", "de", "que"):
            rest = rest[1:]
        query = " ".join(rest).strip()
        if query:
            return Command("do", lambda q=query: memory.forget(q))

    # --- memoria: consultar ---
    if re.search(r"\bque (recuerdas|sabes)\b", n) or "tienes en memoria" in n:
        return Command("do", memory.recall)

    # --- hora / fecha actuales (determinista, sin LLM) ---
    if re.search(r"\b(que|cual|dime|dame|sabes)\b.*\bhora\b", n) or n in ("hora", "la hora", "hora actual"):
        return Command("do", _now_time)
    if re.search(r"\b(que|cual|dime|dame)\b.*\b(dia|fecha)\b", n) or n in ("fecha", "la fecha", "fecha actual"):
        return Command("do", _now_date)

    if _QUESTION.match(n) and not re.search(r"\b(clima|pantalla)\b", n):
        return None

    # --- dictado (preserva el texto original) ---
    for verb in _DICTATE_VERBS:
        m = re.match(rf"\s*{verb}\b[:,]?\s*(.+)", raw, re.IGNORECASE)
        if m:
            payload = m.group(1).strip()
            return Command("do", lambda p=payload: pc.type_text(p),
                           action="type_text", args={"text": payload})

    # --- parar la música (antes que cerrar app y que apagar la PC) ---
    if re.search(rf"\b(apaga|quita|para|deten|corta)(la|le|me)? {_MUSIC}\b", n):
        return Command("do", lambda: pc.media_control("pausa"),
                       action="media_control", args={"action": "pausa"})

    # --- abrir página web (antes que abrir app: detecta dominio o "página/sitio") ---
    if first in _OPEN_VERBS and len(words) > 1:
        rest_n = " ".join(words[1:])
        m_dom = re.search(r"\b([\w-]+\.(?:com|net|org|io|dev|es|gov|edu|co|tv|me|app|ai))\b", rest_n)
        wants_web = any(w in words[1:] for w in ("pagina", "sitio", "web", "url"))
        if m_dom:
            url = m_dom.group(1)
            return Command("do", lambda u=url: pc.open_url(u),
                           action="open_url", args={"url": url})
        if wants_web:
            target = " ".join(w for w in words[1:]
                              if w not in _FILLER and w not in ("pagina", "sitio", "web", "url")).strip()
            if target:
                return Command("do", lambda u=target: pc.open_url(u),
                               action="open_url", args={"url": target})

    # --- buscar archivos (tiene la palabra "archivo": antes que búsqueda web) ---
    if "archivo" in words and any(v in words for v in ("busca", "buscame", "encuentra", "encuentrame", "ubica")):
        rest = [w for w in words if w not in ("busca", "buscame", "encuentra", "encuentrame",
                                              "ubica", "archivo", "archivos") and w not in _FILLER]
        query = " ".join(rest).strip()
        if query:
            return Command("do", lambda q=query: pc.search_files(q),
                           action="search_files", args={"query": query})

    # --- clima ---
    if "clima" in n or "temperatura" in n or re.search(r"\btiempo (hace|va a hacer|esta)\b", n):
        m = re.search(r"\ben (.+)$", raw, re.IGNORECASE)
        city = m.group(1).strip(" ?.!¿") if m else ""
        return Command("do", lambda c=city: web.weather(c),
                       action="get_weather", args={"city": city})

    # --- búsqueda web ---
    if any(v in words for v in ("busca", "buscame", "investiga", "googlea")) or "en internet" in n:
        rest = [w for w in words if w not in ("busca", "buscame", "investiga", "googlea",
                                              "en", "internet", "google", "web")]
        query = " ".join(rest).strip()
        if query:
            return Command("do", lambda q=query: web.web_search(q),
                           action="web_search", args={"query": query})

    # --- mostrar escritorio ---
    if "escritorio" in words and any(w in words for w in ("muestra", "muestrame", "ve", "ir", "ensena")):
        return Command("do", pc.show_desktop, action="show_desktop")

    # --- Nodo: instalar y actualizar juegos ---
    if re.search(r"\b(actualiza|actualizame|actualizar)\b.*\b(juegos?|nodo)\b", n):
        return Command("do", nodo.update_games, action="update_games")
    if first in ("instala", "instalame", "instalar") and len(words) > 1:
        target = _clean_target(words[1:])
        if target and nodo.match(target):
            return Command("do", lambda t=target: nodo.install_game(t),
                           action="install_game", args={"name": target})

    # --- abrir app ---
    names_app = first in ("abre", "abreme", "abrir", "cierra", "cerrar") or not _NOT_AN_APP.search(n)
    if first in _OPEN_VERBS and len(words) > 1 and names_app:
        target = _clean_target(words[1:])
        if target:
            return Command("do", lambda t=target: pc.open_app(t),
                           action="open_app", args={"name": target})

    # --- cerrar app ---
    if first in _CLOSE_VERBS and len(words) > 1 and names_app:
        target = _clean_target(words[1:])
        if target:
            return Command("do", lambda t=target: pc.close_app(t),
                           action="close_app", args={"name": target})

    # --- volumen ---
    if "volumen" in n or "sonido" in n:
        m = re.search(r"\b(\d{1,3})\b", digits(n))
        if m and any(w in n for w in ("al", " a ", "en", "pon", "ponlo", "ajusta", "deja", "ciento")):
            return Command("do", lambda p=int(m.group(1)): pc.set_volume_percent(p),
                           action="set_volume_percent", args={"percent": int(m.group(1))})
        if any(w in n for w in ("silencia", "silencio", "mutea", "mute", "mutealo", "apaga", "quita")):
            return Command("do", lambda: pc.set_volume("silenciar"),
                           action="set_volume", args={"direction": "silenciar"})
        if any(w in n for w in ("sube", "subir", "aumenta", "mas", "arriba")):
            return Command("do", lambda: pc.set_volume("subir"),
                           action="set_volume", args={"direction": "subir"})
        if any(w in n for w in ("baja", "bajar", "reduce", "menos", "abajo")):
            return Command("do", lambda: pc.set_volume("bajar"),
                           action="set_volume", args={"direction": "bajar"})
    if re.search(rf"\b(sub\w*|pon\w*|baj\w*) {_MUSIC} mas (alt|fuerte|baj)", n):
        up = "mas baj" not in n
        return Command("do", lambda: pc.set_volume("subir" if up else "bajar"),
                       action="set_volume", args={"direction": "subir" if up else "bajar"})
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
    if re.search(r"\b(despausa|quita(le)? la pausa)\b", n):
        return Command("do", lambda: pc.media_control("play"),
                       action="media_control", args={"action": "play"})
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
    if re.search(rf"\bapag\w*( {_PC}\b|[.!]*$)", n):
        return Command("confirm", pc.shutdown_pc, action="shutdown_pc")
    if re.search(rf"\breinici\w*( {_PC}\b|[.!]*$)", n):
        return Command("confirm", pc.restart_pc, action="restart_pc")
    if re.search(r"\b(suspende|suspender|duerme|hiberna)\b", n):
        return Command("confirm", pc.sleep_pc, action="sleep_pc")
    if re.search(r"\bbloque", n) and any(w in n for w in ("pc", "sesion", "pantalla", "computadora", "equipo")):
        return Command("confirm", pc.lock_pc, action="lock_pc")

    return None
