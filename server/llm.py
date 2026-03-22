import asyncio
import logging
from typing import List

from openai import OpenAI

from config import config

logger = logging.getLogger(__name__)

_OPENROUTER_HEADERS = {
    "HTTP-Referer": "serina-desk-companion",
    "X-Title": "Serina",
}


class LLM:
    """
    Wrapper around the OpenRouter API (OpenAI-compatible) with optional
    per-session conversation memory.  Each Session creates its own LLM
    instance so history is isolated between devices/connections.
    """

    def __init__(self):
        self.client = OpenAI(
            api_key=config.openrouter_api_key,
            base_url="https://openrouter.ai/api/v1",
            default_headers=_OPENROUTER_HEADERS,
        )
        self._history: List[dict] = []
        logger.info(
            f"LLM initialized — model: {config.claude_model}, "
            f"history_turns: {config.claude_history_turns}"
        )

    def clear_history(self):
        """Reset conversation memory (e.g. on reconnect)."""
        self._history.clear()
        logger.info("LLM history cleared")

    def _trim_history(self):
        max_turns = config.claude_history_turns
        if max_turns <= 0:
            self._history.clear()
            return
        max_messages = max_turns * 2
        if len(self._history) > max_messages:
            self._history = self._history[-max_messages:]

    async def chat(self, user_text: str) -> str:
        """Send user text to the model (with history), return the response string."""
        logger.info(f"LLM input: '{user_text}'")

        # Build full messages list: system + history + new user turn
        messages = [{"role": "system", "content": config.claude_system_prompt}]
        messages.extend(self._history)
        messages.append({"role": "user", "content": user_text})

        self._history.append({"role": "user", "content": user_text})

        response = await asyncio.to_thread(
            self.client.chat.completions.create,
            model=config.claude_model,
            max_tokens=config.claude_max_tokens,
            messages=messages,
        )

        reply = response.choices[0].message.content or ""
        self._history.append({"role": "assistant", "content": reply})
        self._trim_history()

        logger.info(
            f"LLM output: '{reply}' "
            f"(history: {len(self._history) // 2} turns)"
        )
        return reply
