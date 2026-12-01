from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
import time
from collections import deque
from collections.abc import Callable, Iterator
from typing import Any

from neo import config
from neo.brain import tools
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


class Brain:
    """Cerebro de NEO.

    Piensa en local con Ollama. Si Ollama falla y hay clave de Groq, cae a Groq
    (solo conversación, sin acciones). Tras cada ``ask`` deja en ``self.pending``
    una acción sensible que espera confirmación verbal, o ``None``.

    El historial en RAM está acotado a ``HISTORY_TURNS`` turnos: así la latencia no
    crece con la sesión y el system prompt nunca queda fuera de ``num_ctx``. El
    historial completo sigue en ``conversation.db``.
    """

    def __init__(self) -> None:
        self.turns: deque[dict[str, str]] = deque(
            conversation.load_recent(), maxlen=max(2, config.HISTORY_TURNS * 2)
        )
        self.pending: tuple[Callable[[], str], str] | None = None
        self.backend = ""

        self._ollama = None
        self._groq = None

        if config.BRAIN_BACKEND in ("ollama", "auto"):
            self._ollama = self._init_ollama()
        if (config.BRAIN_BACKEND == "groq" or config.BRAIN_FALLBACK_GROQ) and config.GROQ_API_KEY:
            self._groq = self._init_groq()

        if self._ollama is None and self._groq is None:
            raise RuntimeError(
                "No hay cerebro disponible: Ollama no responde y no hay GROQ_API_KEY."
            )
        if self._ollama is not None:
            self._preload()

    # ---------- inicialización de backends ----------
    def _init_ollama(self):
        from ollama import Client

        client = Client(host=config.OLLAMA_HOST)
        if self._alive(client):
            return client

        if config.OLLAMA_AUTOSTART:
            self._spawn_ollama()

        # El servidor puede tardar en levantar (más aún recién iniciada la sesión).
        for _ in range(20):
            time.sleep(1.5)
            if self._alive(client):
                return client
        log.warning("Ollama no disponible tras varios intentos.")
        return None

    @staticmethod
    def _alive(client) -> bool:
        try:
            client.list()
            return True
        except Exception:  # noqa: BLE001
            return False

    @staticmethod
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
                log.error("Ollama no tiene el modelo %s. Descárgalo con: ollama pull %s "
                          "o cambia OLLAMA_MODEL en .env", config.OLLAMA_MODEL, config.OLLAMA_MODEL)
            else:
                log.warning("No pude precargar %s", config.OLLAMA_MODEL, exc_info=True)

    @staticmethod
    def _init_groq():
        try:
            from groq import Groq

            return Groq(api_key=config.GROQ_API_KEY)
        except Exception:  # noqa: BLE001
            log.exception("Groq no disponible")
            return None

    def describe(self) -> str:
        if self._ollama is not None:
            return f"local · {config.OLLAMA_MODEL}"
        return f"groq · {config.GROQ_MODEL}"

    # ---------- prompts e historial ----------
    @staticmethod
    def _with_memory(prompt: str) -> str:
        block = memory.prompt_block()
        return f"{prompt}\n\n{block}" if block else prompt

    def _messages(self, system: str, text: str) -> list[dict[str, Any]]:
        return [{"role": "system", "content": system}, *self.turns,
                {"role": "user", "content": text}]

    def _remember(self, text: str, reply: str) -> None:
        for role, content in (("user", text), ("assistant", reply)):
            self.turns.append({"role": role, "content": content})
            conversation.record(role, content)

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
        a conversación por Groq (texto, sin acciones).
        """
        self.pending = None
        if self._ollama is None:
            return (self.ask(text), [])

        system = self._with_memory(config.AGENT_PROMPT)
        if hints:
            system = f"{system}\n\n{hints}"
        try:
            msg = self._chat(self._messages(system, text), tools=tools.TOOLS)["message"]
        except Exception:  # noqa: BLE001
            log.exception("Falló Ollama en modo agente; intento el respaldo")
            return (self._fallback(text), [])

        content = (msg.get("content") or "").strip()
        self.backend = "ollama"
        self._remember(text, content or "(acción)")
        return (content, _tool_calls(msg))

    def propose_stream(self, text: str, hints: str = "") -> tuple[Iterator[str], list[dict[str, Any]]]:
        """Como :meth:`propose_raw`, pero si el modelo conversa devuelve sus frases
        en streaming mientras las genera.

        Lee el stream hasta saber qué es: si aparecen tool-calls lo consume entero y
        devuelve ``(iter(()), calls)``; si antes llega una frase completa sin
        tool-calls, devuelve ``(frases, [])`` y el resto se genera al iterar.
        """
        self.pending = None
        if self._ollama is None:
            return (iter([self.ask(text)]), [])

        system = self._with_memory(config.AGENT_PROMPT)
        if hints:
            system = f"{system}\n\n{hints}"
        try:
            chunks = iter(self._chat(self._messages(system, text), tools=tools.TOOLS, stream=True))
            splitter = SentenceSplitter(config.STREAM_MIN_CHARS)
            parts: list[str] = []
            calls: list[dict[str, Any]] = []
            ready: list[str] = []
            for chunk in chunks:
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
            return iter([self._fallback(text)]) if self._groq is not None else iter(())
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
        if self._groq is None:
            raise RuntimeError("Ningún backend del cerebro respondió.")
        reply = self._ask_groq(self._messages(self._with_memory(config.SYSTEM_PROMPT), text))
        self.backend = "groq"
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

    # ---------- Groq (respaldo conversacional, sin herramientas) ----------
    def _ask_groq(self, messages: list[dict[str, Any]]) -> str:
        params: dict[str, Any] = {
            "model": config.GROQ_MODEL,
            "max_tokens": config.MAX_TOKENS,
            "messages": [
                {"role": m["role"], "content": m["content"]}
                for m in messages
                if m["role"] in ("system", "user", "assistant") and m.get("content")
            ],
        }
        if "gpt-oss" in config.GROQ_MODEL:
            params["reasoning_effort"] = config.GROQ_REASONING_EFFORT
        completion = self._groq.chat.completions.create(**params)
        return (completion.choices[0].message.content or "").strip()
