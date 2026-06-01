from __future__ import annotations

from groq import Groq

import config


class Brain:
    def __init__(self) -> None:
        if not config.GROQ_API_KEY:
            raise RuntimeError(
                "Falta GROQ_API_KEY. Revisa el archivo .env."
            )
        self.client = Groq(api_key=config.GROQ_API_KEY)
        self.history: list[dict[str, str]] = [
            {"role": "system", "content": config.SYSTEM_PROMPT}
        ]

    def ask(self, text: str) -> str:
        self.history.append({"role": "user", "content": text})
        completion = self.client.chat.completions.create(
            model=config.GROQ_MODEL,
            max_tokens=config.MAX_TOKENS,
            messages=self.history,
        )
        reply = (completion.choices[0].message.content or "").strip()
        self.history.append({"role": "assistant", "content": reply})
        return reply
