from __future__ import annotations

import json
from typing import Any, Callable

import config
import tools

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
        last: Exception | None = None
        # Al iniciar sesión, el servicio de Ollama puede tardar en levantar.
        for attempt in range(8):
            try:
                client.list()  # comprueba que el servicio responde
                return client
            except Exception as exc:  # noqa: BLE001
                last = exc
                time.sleep(1.5)
        print(f"[Brain] Ollama no disponible tras varios intentos: {last}")
        return None

    def _init_groq(self):
        try:
            from groq import Groq

            return Groq(api_key=config.GROQ_API_KEY)
        except Exception as exc:  # noqa: BLE001
            print(f"[Brain] Groq no disponible: {exc}")
            return None

    def describe(self) -> str:
        if self._ollama is not None:
            return f"local · {config.OLLAMA_MODEL}"
        return f"groq · {config.GROQ_MODEL}"

    # ---------- API pública ----------
    def ask(self, text: str) -> str:
        self.pending = None
        self.history.append({"role": "user", "content": text})

        if self._ollama is not None:
            try:
                reply = self._ask_ollama()
                self.backend = "ollama"
                self.history.append({"role": "assistant", "content": reply})
                return reply
            except Exception as exc:  # noqa: BLE001
                print(f"[Brain] Falló Ollama, intento respaldo: {exc}")

        if self._groq is not None:
            reply = self._ask_groq()
            self.backend = "groq"
            self.history.append({"role": "assistant", "content": reply})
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
                tools=tools.TOOLS if config.PC_CONTROL_ENABLED else None,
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
        completion = self._groq.chat.completions.create(
            model=config.GROQ_MODEL,
            max_tokens=config.MAX_TOKENS,
            messages=[
                {"role": m["role"], "content": m["content"]}
                for m in self.history
                if m["role"] in ("system", "user", "assistant") and m.get("content")
            ],
        )
        return (completion.choices[0].message.content or "").strip()
