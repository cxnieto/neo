from __future__ import annotations

import json
import logging
from typing import Any, Callable

from neo import config
from neo.brain import tools
from neo.memory import conversation
from neo.memory import facts as memory

log = logging.getLogger("neo.brain")

MAX_TOOL_ROUNDS = 5


class Brain:
    """Cerebro de NEO.

    Por defecto piensa en local con Ollama (sin API). Si Ollama no está
    disponible y hay clave de Groq configurada, cae a Groq como respaldo.
    Tras cada ``ask`` deja en ``self.pending`` una acción sensible que espera
    confirmación verbal, o ``None``.
    """

    def __init__(self) -> None:
        self.history: list[dict[str, Any]] = [
            {"role": "system", "content": config.SYSTEM_PROMPT}
        ]
        # Continuidad entre sesiones: recupera los últimos turnos persistidos.
        self.history.extend(conversation.load_recent())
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

    # ---------- inicialización de backends ----------
    def _init_ollama(self):
        import time

        from ollama import Client

        client = Client(host=config.OLLAMA_HOST)

        def alive() -> bool:
            try:
                client.list()  # comprueba que el servicio responde
                return True
            except Exception:  # noqa: BLE001
                return False

        if alive():
            return client

        # Ollama no responde. En modo offline autosuficiente, NEO lo levanta.
        if config.OLLAMA_AUTOSTART:
            self._spawn_ollama()

        last: Exception | None = None
        # El servidor puede tardar en levantar (más aún recién iniciada la sesión).
        for _ in range(20):
            try:
                client.list()
                return client
            except Exception as exc:  # noqa: BLE001
                last = exc
                time.sleep(1.5)
        log.warning("Ollama no disponible tras varios intentos: %s", last)
        return None

    def _spawn_ollama(self) -> None:
        import os
        import shutil
        import subprocess

        exe = config.OLLAMA_EXE or shutil.which("ollama") or ""
        if not exe or not os.path.exists(exe):
            log.warning("No encontré ollama.exe para autoarrancar el cerebro local.")
            return
        try:
            flags = 0x08000000 if os.name == "nt" else 0  # CREATE_NO_WINDOW
            subprocess.Popen(
                [exe, "serve"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=flags,
            )
            log.info("Ollama lanzado por NEO (modo offline).")
        except Exception:  # noqa: BLE001
            log.exception("No pude lanzar Ollama")

    def _init_groq(self):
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

    # ---------- system prompt (con memoria persistente) ----------
    def _system_content(self) -> str:
        block = memory.prompt_block()
        return f"{config.SYSTEM_PROMPT}\n\n{block}" if block else config.SYSTEM_PROMPT

    def _agent_system_content(self) -> str:
        block = memory.prompt_block()
        return f"{config.AGENT_PROMPT}\n\n{block}" if block else config.AGENT_PROMPT

    # ---------- modo agente: propone (no ejecuta) ----------
    def propose_raw(self, text: str, hints: str = "") -> tuple[str, list[dict[str, Any]]]:
        """Una ronda con el LLM en modo agente.

        Devuelve ``(texto, tool_calls)`` SIN ejecutar herramientas ni hacer loop.
        ``hints`` es un bloque few-shot de experiencias pasadas que se anexa al prompt.
        Cada tool-call se normaliza a ``{"name", "args"}``. Si no hay cerebro local
        degrada a conversación de respaldo (texto, sin acciones).
        """
        self.pending = None
        if self._ollama is None:
            return (self.ask(text), [])

        system = self._agent_system_content()
        if hints:
            system = f"{system}\n\n{hints}"
        messages: list[Any] = [{"role": "system", "content": system}]
        messages += [
            m for m in self.history
            if m["role"] in ("user", "assistant") and m.get("content")
        ]
        messages.append({"role": "user", "content": text})

        resp = self._ollama.chat(
            model=config.OLLAMA_MODEL,
            messages=messages,
            tools=tools.TOOLS,
            options={"num_predict": config.MAX_TOKENS},
        )
        msg = resp["message"]
        content = (msg.get("content") or "").strip()
        self.backend = "ollama"

        # Mantén el historial conversacional coherente para la siguiente vuelta.
        self.history.append({"role": "user", "content": text})
        self.history.append({"role": "assistant", "content": content or "(acción)"})
        conversation.record("user", text)
        conversation.record("assistant", content or "(acción)")

        calls: list[dict[str, Any]] = []
        for call in (msg.get("tool_calls") or []):
            fn = call.get("function") or {}
            name = fn.get("name")
            args = fn.get("arguments") or {}
            if isinstance(args, str):
                try:
                    args = json.loads(args)
                except json.JSONDecodeError:
                    args = {}
            if name:
                calls.append({"name": name, "args": dict(args)})
        return (content, calls)

    # ---------- API pública ----------
    def ask(self, text: str) -> str:
        self.pending = None
        # Refresca el system prompt con los hechos guardados (incl. esta sesión).
        if self.history and self.history[0]["role"] == "system":
            self.history[0]["content"] = self._system_content()
        else:
            self.history.insert(0, {"role": "system", "content": self._system_content()})
        self.history.append({"role": "user", "content": text})
        conversation.record("user", text)

        if self._ollama is not None:
            try:
                reply = self._ask_ollama()
                self.backend = "ollama"
                self.history.append({"role": "assistant", "content": reply})
                conversation.record("assistant", reply)
                return reply
            except Exception:  # noqa: BLE001
                log.exception("Falló Ollama; intento el respaldo")

        if self._groq is not None:
            reply = self._ask_groq()
            self.backend = "groq"
            self.history.append({"role": "assistant", "content": reply})
            conversation.record("assistant", reply)
            return reply

        raise RuntimeError("Ningún backend del cerebro respondió.")

    # ---------- Ollama (con herramientas) ----------
    def _ask_ollama(self) -> str:
        work: list[Any] = list(self.history)
        final = ""
        for _ in range(MAX_TOOL_ROUNDS):
            resp = self._ollama.chat(
                model=config.OLLAMA_MODEL,
                messages=work,
                tools=tools.TOOLS if config.BRAIN_USE_TOOLS else None,
                options={"num_predict": config.MAX_TOKENS},
            )
            msg = resp["message"]
            work.append(msg)
            final = (msg.get("content") or "").strip()

            calls = msg.get("tool_calls") or []
            if not calls:
                break

            for call in calls:
                name = call["function"]["name"]
                args = call["function"]["arguments"] or {}
                if isinstance(args, str):
                    try:
                        args = json.loads(args)
                    except json.JSONDecodeError:
                        args = {}
                result, pending = tools.dispatch(name, dict(args))
                if pending is not None:
                    self.pending = pending if isinstance(pending, tuple) else (pending, name)
                work.append({"role": "tool", "tool_name": name, "content": result})

        return final or "Hecho, Mr. C."

    # ---------- Groq (respaldo conversacional, sin herramientas) ----------
    def _ask_groq(self) -> str:
        params = {
            "model": config.GROQ_MODEL,
            "max_tokens": config.MAX_TOKENS,
            "messages": [
                {"role": m["role"], "content": m["content"]}
                for m in self.history
                if m["role"] in ("system", "user", "assistant") and m.get("content")
            ],
        }
        if "gpt-oss" in config.GROQ_MODEL:
            params["reasoning_effort"] = config.GROQ_REASONING_EFFORT
        completion = self._groq.chat.completions.create(**params)
        return (completion.choices[0].message.content or "").strip()
