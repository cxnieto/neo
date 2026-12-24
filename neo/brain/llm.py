from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
import time
from collections.abc import Callable, Iterator
from typing import Any

from neo import config
from neo.brain import cloud, tools
from neo.memory import conversation
from neo.memory import facts as memory
from neo.text import SentenceSplitter

log = logging.getLogger("neo.brain")

MAX_TOOL_ROUNDS = 5
_CREATE_NO_WINDOW = 0x08000000


def _parse_args(raw: Any) -> dict[str, Any]:
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except json.JSONDecodeError:
            return {}
    return dict(raw or {})


def _tool_calls(msg: Any) -> list[dict[str, Any]]:
    """Normaliza los tool-calls de Ollama a ``[{"name", "args"}]``."""
    calls: list[dict[str, Any]] = []
    for call in msg.get("tool_calls") or []:
        fn = call.get("function") or {}
        name = fn.get("name")
        if name:
            calls.append({"name": name, "args": _parse_args(fn.get("arguments"))})
    return calls


def connect_ollama():
    """Cliente de Ollama; lo arranca si hace falta. None si no hay forma."""
    from ollama import Client

    client = Client(host=config.OLLAMA_HOST)
    if _alive(client):
        return client

    if config.OLLAMA_AUTOSTART:
        _spawn_ollama()

    # El servidor puede tardar en levantar (más aún recién iniciada la sesión).
    for _ in range(20):
        time.sleep(1.5)
        if _alive(client):
            return client
    log.warning("Ollama no disponible tras varios intentos.")
    return None


def _alive(client) -> bool:
    try:
        client.list()
        return True
    except Exception:  # noqa: BLE001
        return False


def _spawn_ollama() -> None:
    exe = config.OLLAMA_EXE or shutil.which("ollama") or ""
    if not exe or not os.path.exists(exe):
        log.warning("No encontré ollama.exe para autoarrancar el cerebro local.")
        return
    try:
        subprocess.Popen(
            [exe, "serve"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=_CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
        log.info("Ollama lanzado por NEO (modo offline).")
    except Exception:  # noqa: BLE001
        log.exception("No pude lanzar Ollama")


class Brain:
    """Cerebro de NEO.

    Piensa en local con Ollama. Solo si ``CLOUD_ENABLED`` está activo y Ollama falla,
    pregunta a la nube por llm-relay, y le manda la pregunta y nada más: ni memoria, ni
    historial, ni documentos.

    El prompt se arma para que Ollama reutilice lo ya leído: el sistema no cambia entre
    turnos, los ejemplos aprendidos van en el mensaje del usuario y el historial se recorta
    por bloques (quitar un turno cada vez obligaría a releerlo entero cada vez).

    Con ``hold()`` lo que se genere queda en borrador hasta ``commit()``; ``discard()`` lo
    tira. Así NEO puede pensar mientras Mr. C quizá no terminó de hablar.
    """

    def __init__(self) -> None:
        self.turns: list[dict[str, str]] = list(conversation.load_recent())
        self.pending: tuple[Callable[[], str], str] | None = None
        self.backend = ""
        self.trouble = ""  # por qué no hay cerebro local, dicho para Mr. C
        self.documents: set[str] = set()  # respuestas del historial que salieron de sus archivos

        self._draft: list[tuple[str, str]] | None = None
        self._live: Any = None
        self._ollama = None
        self._cloud = cloud.Cloud() if cloud.available() else None

        if config.BRAIN_BACKEND in ("ollama", "auto"):
            self._ollama = connect_ollama()
        if self._ollama is None:
            self.trouble = "Ollama no responde, Mr. C. Ábrelo y vuelve a iniciarme."
        else:
            self._preload()

    # ---------- inicialización de backends ----------
    def _preload(self) -> None:
        """Carga el modelo en VRAM al arrancar: la 1.ª respuesta no paga la carga."""
        start = time.perf_counter()
        try:
            self._ollama.generate(
                model=config.OLLAMA_MODEL, prompt="",
                keep_alive=config.OLLAMA_KEEP_ALIVE, options=self._opts(),
            )
            log.info("Modelo %s en memoria (%.0f ms).", config.OLLAMA_MODEL,
                     (time.perf_counter() - start) * 1000)
        except Exception as exc:  # noqa: BLE001
            if getattr(exc, "status_code", None) == 404:
                self.trouble = (f"Me falta el modelo {config.OLLAMA_MODEL}, Mr. C. "
                                "Puedo cumplir órdenes simples, pero no conversar.")
                log.error("Ollama no tiene el modelo %s. Descárgalo con: ollama pull %s "
                          "o cambia OLLAMA_MODEL en .env", config.OLLAMA_MODEL, config.OLLAMA_MODEL)
            else:
                log.warning("No pude precargar %s", config.OLLAMA_MODEL, exc_info=True)

    def describe(self) -> str:
        if self._ollama is not None:
            return f"local · {config.OLLAMA_MODEL}"
        return f"nube · {config.GROQ_MODEL}" if self._cloud else "sin Ollama: solo órdenes simples"

    # ---------- prompts e historial ----------
    @staticmethod
    def _with_memory(prompt: str) -> str:
        block = memory.prompt_block()
        return f"{prompt}\n\n{block}" if block else prompt

    def _messages(self, system: str, text: str, hints: str = "") -> list[dict[str, Any]]:
        asked = f"{hints}\n\nPedido: {text}" if hints else text
        return [{"role": "system", "content": system}, *self.turns, {"role": "user", "content": asked}]

    def hold(self) -> None:
        self._draft = []

    def commit(self) -> None:
        draft, self._draft, self._live = self._draft or [], None, None
        for text, reply in draft:
            self._remember(text, reply)

    def discard(self) -> None:
        live, self._draft, self._live = self._live, None, None
        if live is not None:
            live.close()  # cierra la conexión: Ollama deja de generar

    def _remember(self, text: str, reply: str, private: bool = False) -> None:
        if self._draft is not None:
            self._draft.append((text, reply))
            return
        if private:
            self.documents.add(reply)
        for role, content in (("user", text), ("assistant", reply)):
            self.turns.append({"role": role, "content": content})
            if not private:
                conversation.record(role, content)
        limit = max(2, config.HISTORY_TURNS * 2)
        if len(self.turns) > limit:
            keep = limit // 4 * 2
            self.turns = self.turns[len(self.turns) - keep:]
            self.documents &= {t["content"] for t in self.turns}

    def remember_document(self, question: str, answer: str) -> None:
        """Deja la respuesta a mano para "explícame más". No se guarda en disco."""
        self._remember(question, answer, private=True)

    @staticmethod
    def _opts() -> dict[str, int]:
        return {"num_predict": config.MAX_TOKENS, "num_ctx": config.OLLAMA_NUM_CTX}

    def _chat(self, messages: list[Any], **kwargs: Any):
        return self._ollama.chat(
            model=config.OLLAMA_MODEL, messages=messages, options=self._opts(),
            keep_alive=config.OLLAMA_KEEP_ALIVE, **kwargs,
        )

    # ---------- modo agente: propone (no ejecuta) ----------
    def propose_raw(self, text: str, hints: str = "") -> tuple[str, list[dict[str, Any]]]:
        """Una ronda con el LLM en modo agente.

        Devuelve ``(texto, tool_calls)`` SIN ejecutar herramientas. ``hints`` es un
        bloque few-shot de experiencias pasadas. Si Ollama no está o falla, degrada
        al respaldo (texto, sin acciones).
        """
        self.pending = None
        if self._ollama is None:
            return (self.ask(text), [])

        system = self._with_memory(config.AGENT_PROMPT)
        try:
            msg = self._chat(self._messages(system, text, hints), tools=tools.TOOLS)["message"]
        except Exception:  # noqa: BLE001
            log.exception("Falló Ollama en modo agente; intento el respaldo")
            return (self._fallback(text), [])

        content = (msg.get("content") or "").strip()
        self.backend = "ollama"
        self._remember(text, content or "(acción)")
        return (content, _tool_calls(msg))

    def propose_stream(self, text: str, hints: str = "", stop: Callable[[], bool] = lambda: False,
                       ) -> tuple[Iterator[str], list[dict[str, Any]]]:
        """Como :meth:`propose_raw`, pero si el modelo conversa devuelve sus frases
        en streaming mientras las genera.

        Lee el stream hasta saber qué es: si aparecen tool-calls lo consume entero y
        devuelve ``(iter(()), calls)``; si antes llega una frase completa sin
        tool-calls, devuelve ``(frases, [])`` y el resto se genera al iterar. Si ``stop()``
        pasa a ser cierto (Mr. C siguió hablando), abandona y no devuelve nada.
        """
        self.pending = None
        if self._ollama is None:
            return (iter([self.ask(text)]), [])

        system = self._with_memory(config.AGENT_PROMPT)
        try:
            chunks = iter(self._chat(self._messages(system, text, hints), tools=tools.TOOLS, stream=True))
            self._live = chunks
            splitter = SentenceSplitter(config.STREAM_MIN_CHARS)
            parts: list[str] = []
            calls: list[dict[str, Any]] = []
            ready: list[str] = []
            for chunk in chunks:
                if stop():
                    self.discard()
                    return (iter(()), [])
                msg = chunk["message"]
                calls += _tool_calls(msg)
                delta = msg.get("content") or ""
                parts.append(delta)
                if not calls:
                    ready += splitter.feed(delta)
                    if ready:
                        self.backend = "ollama"
                        return (self._continue(text, chunks, splitter, parts, ready), [])
        except Exception:  # noqa: BLE001
            log.exception("Falló Ollama en modo agente; intento el respaldo")
            return (iter([self._fallback(text)]), [])

        content = "".join(parts).strip()
        self.backend = "ollama"
        self._remember(text, content or "(acción)")
        if calls:
            return (iter(()), calls)
        return (iter([content] if content else []), [])

    def ask_stream(self, text: str) -> Iterator[str]:
        """Conversación en streaming: devuelve frases completas mientras se generan."""
        self.pending = None
        if self._ollama is None:
            return iter([self._fallback(text)])
        messages = self._messages(self._with_memory(config.SYSTEM_PROMPT), text)
        try:
            chunks = iter(self._chat(messages, stream=True))
            first = next(chunks)
        except StopIteration:
            return iter(())
        except Exception:  # noqa: BLE001
            log.exception("Falló Ollama en streaming; intento el respaldo")
            return iter([self._fallback(text)])
        self.backend = "ollama"
        splitter = SentenceSplitter(config.STREAM_MIN_CHARS)
        delta = first["message"].get("content") or ""
        return self._continue(text, chunks, splitter, [delta], splitter.feed(delta))

    def _continue(self, text: str, chunks: Iterator[Any], splitter: SentenceSplitter,
                  parts: list[str], ready: list[str]) -> Iterator[str]:
        """Genera el resto de frases y guarda el turno al terminar o al cortarlo."""
        try:
            yield from ready
            for chunk in chunks:
                msg = chunk["message"]
                if msg.get("tool_calls"):
                    log.warning("Tool-calls después de empezar a hablar; se ignoran.")
                delta = msg.get("content") or ""
                parts.append(delta)
                yield from splitter.feed(delta)
            rest = splitter.flush()
            if rest:
                yield rest
        except Exception:  # noqa: BLE001
            log.exception("El stream del LLM se cortó")
        finally:
            close = getattr(chunks, "close", None)
            if close is not None:
                close()  # cierra la conexión HTTP: Ollama deja de generar
            self._remember(text, "".join(parts).strip() or "(acción)")

    # ---------- conversación ----------
    def ask(self, text: str) -> str:
        self.pending = None
        if self._ollama is not None:
            try:
                reply = self._ask_ollama(self._messages(self._with_memory(config.SYSTEM_PROMPT), text))
                self.backend = "ollama"
                self._remember(text, reply)
                return reply
            except Exception:  # noqa: BLE001
                log.exception("Falló Ollama; intento el respaldo")
        return self._fallback(text)

    def _fallback(self, text: str) -> str:
        if self._cloud is None:
            self.backend = "none"
            return self.trouble or "Mi modelo local falló, Mr. C. Mira el registro de errores en el panel."
        reply = self._cloud.ask(text)
        self.backend = "cloud"
        self._remember(text, reply)
        return reply

    # ---------- Ollama (con herramientas opcionales) ----------
    def _ask_ollama(self, work: list[Any]) -> str:
        final = ""
        for _ in range(MAX_TOOL_ROUNDS):
            msg = self._chat(work, tools=tools.TOOLS if config.BRAIN_USE_TOOLS else None)["message"]
            work.append(msg)
            final = (msg.get("content") or "").strip()

            calls = _tool_calls(msg)
            if not calls:
                break
            for call in calls:
                result, pending = tools.dispatch(call["name"], call["args"])
                if pending is not None:
                    self.pending = (pending, call["name"])
                work.append({"role": "tool", "tool_name": call["name"], "content": result})

        return final or "Hecho, Mr. C."

    # ---------- documentos (solo local) ----------
    def stream_private(self, messages: list[dict[str, str]]) -> Iterator[str]:
        """Texto en streaming del modelo local. Nunca usa la nube, ni como respaldo."""
        if self._ollama is None:
            raise RuntimeError(self.trouble or "Ollama no responde")
        options = self._opts() | {"temperature": 0}
        for chunk in self._ollama.chat(model=config.OLLAMA_MODEL, messages=messages, options=options,
                                       keep_alive=config.OLLAMA_KEEP_ALIVE, stream=True):
            yield chunk["message"].get("content") or ""
