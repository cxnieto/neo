"""La nube, solo si Mr. C la activa. Pasa por llm-relay: tope diario de gasto, tiempo máximo
y pausa cuando el proveedor falla.

Recibe la pregunta suelta. Nada de aquí ve la memoria, el historial ni los documentos.
"""
from __future__ import annotations

import asyncio
import logging
import threading
from pathlib import Path

from neo import config

log = logging.getLogger("neo.cloud")


def available() -> bool:
    return bool((config.CLOUD_ENABLED or config.BRAIN_BACKEND == "groq") and config.GROQ_API_KEY)


class Cloud:
    def __init__(self, database: str | None = None) -> None:
        from llm_relay import Config, Relay

        spec = {
            "relay": {"database": database or str(Path(config.NEO_DB).with_name("relay.db"))},
            "targets": {"cloud": {
                "url": config.CLOUD_URL, "model": config.GROQ_MODEL, "key_env": "GROQ_API_KEY",
                "input_price": config.CLOUD_INPUT_PRICE, "output_price": config.CLOUD_OUTPUT_PRICE,
                "max_output": config.MAX_TOKENS, "timeout": config.CLOUD_TIMEOUT,
            }},
            "routes": {"chat": {"targets": ["cloud"]}},
            "clients": {"neo": {"daily_usd": config.CLOUD_DAILY_USD}},
        }
        self._loop = asyncio.new_event_loop()
        threading.Thread(target=self._loop.run_forever, name="neo-cloud", daemon=True).start()

        async def build() -> Relay:
            return Relay(Config.read(spec))

        self._relay = asyncio.run_coroutine_threadsafe(build(), self._loop).result()
        self._client = self._relay.config.clients["neo"]

    def ask(self, text: str) -> str:
        from llm_relay import Problem

        body = {"model": "chat", "max_tokens": config.MAX_TOKENS, "messages": [
            {"role": "system", "content": config.SYSTEM_PROMPT}, {"role": "user", "content": text}]}
        if "gpt-oss" in config.GROQ_MODEL:
            body["reasoning_effort"] = config.GROQ_REASONING_EFFORT
        try:
            work = asyncio.run_coroutine_threadsafe(self._relay.complete(self._client, body), self._loop)
            answer, _ = work.result(timeout=config.CLOUD_TIMEOUT + 5)
        except Problem as e:
            log.warning("La nube no respondió: %s", e.message)
            if e.kind == "budget_exceeded":
                return "Llegué al tope de gasto de hoy en la nube, Mr. C."
            return "Ni mi modelo local ni la nube responden, Mr. C."
        return "Desde la nube: " + (answer["choices"][0]["message"].get("content") or "").strip()

    def spent_usd(self) -> float:
        return self._relay.store.spent("neo") / 1e9
