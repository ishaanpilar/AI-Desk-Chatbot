"""
doe_orchestrator.py — DOE agentic loop with streaming support.

Uses OpenRouter (OpenAI-compatible API) with function-calling for tool dispatch.
Provides two public interfaces:
  - chat(user_text)        -> str                      blocking, full response
  - chat_stream(user_text) -> AsyncGenerator[str, None] yields sentences as ready
"""

import asyncio
import json
import logging
from typing import Any, AsyncGenerator, Callable, Awaitable

from openai import AsyncOpenAI

from config import config
from directive_loader import build_system_prompt
from memory_db import MemoryDB
from script_runner import run_script
from tool_registry import load_all_tools

logger = logging.getLogger(__name__)

MAX_TOOL_ROUNDS = 5

_OPENROUTER_HEADERS = {
    "HTTP-Referer": "serina-desk-companion",
    "X-Title": "Serina",
}

# Sentence boundary separators — longest first so ". " beats "."
_SENTENCE_SEPS = (". ", "? ", "! ", "\n")


def _to_openai_tool(anthropic_tool: dict) -> dict:
    """Convert an Anthropic-format tool definition to OpenAI function format."""
    return {
        "type": "function",
        "function": {
            "name": anthropic_tool["name"],
            "description": anthropic_tool.get("description", ""),
            "parameters": anthropic_tool.get(
                "input_schema", {"type": "object", "properties": {}}
            ),
        },
    }


def _extract_sentence(text: str) -> tuple[str, str]:
    """
    Extract the first complete sentence from `text`.
    Returns (sentence, remaining_text) or ("", text) if no boundary found.
    Finds the EARLIEST boundary across all separators.
    """
    earliest_idx = -1
    earliest_sep = ""
    for sep in _SENTENCE_SEPS:
        idx = text.find(sep)
        if idx != -1 and (earliest_idx == -1 or idx < earliest_idx):
            earliest_idx = idx
            earliest_sep = sep
    if earliest_idx == -1:
        return "", text
    sentence = text[: earliest_idx + len(earliest_sep)].strip()
    remainder = text[earliest_idx + len(earliest_sep) :]
    return sentence, remainder


class DOEOrchestrator:
    """
    Per-session DOE orchestrator using AsyncOpenAI pointed at OpenRouter.
    Drop-in replacement for the old LLM class — same .chat() and .clear_history()
    interface, plus new .chat_stream() for low-latency sentence-level streaming.
    """

    def __init__(
        self,
        send_state_callback: Callable[[str], Awaitable[None]] | None = None,
        timer_callback: Callable[[float], Awaitable[None]] | None = None,
    ):
        self.client = AsyncOpenAI(
            api_key=config.openrouter_api_key,
            base_url="https://openrouter.ai/api/v1",
            default_headers=_OPENROUTER_HEADERS,
        )
        self.memory = MemoryDB()
        self._history: list[dict] = []
        self._send_state = send_state_callback
        self._timer_callback = timer_callback

        self._system_prompt: str = build_system_prompt(self.memory.context_summary())
        self._tools: list[dict] = [_to_openai_tool(t) for t in load_all_tools()]
        logger.info(
            f"DOEOrchestrator initialized — "
            f"{len(self._tools)} tools, "
            f"{len(self._system_prompt)} chars in system prompt"
        )

    # -------------------------------------------------------------------------
    # Public interface
    # -------------------------------------------------------------------------

    async def chat(self, user_text: str) -> str:
        """Blocking: returns the full response string. Tool calls handled internally."""
        logger.info(f"DOE input: '{user_text}'")
        self._history.append({"role": "user", "content": user_text})
        messages = [{"role": "system", "content": self._system_prompt}]
        messages.extend(self._history)

        response_text = await self._agentic_loop(messages)

        self._history.append({"role": "assistant", "content": response_text})
        self._trim_history()
        logger.info(f"DOE output: '{response_text}'")
        return response_text

    async def chat_stream(self, user_text: str) -> AsyncGenerator[str, None]:
        """
        Streaming: yields complete sentences as the LLM generates them.
        Tool-call rounds are handled transparently (blocking per round);
        the final text-generation round is fully streamed.
        Conversation history is updated with the full concatenated response
        after the generator is exhausted.
        """
        logger.info(f"DOE stream input: '{user_text}'")
        self._history.append({"role": "user", "content": user_text})
        messages = [{"role": "system", "content": self._system_prompt}]
        messages.extend(self._history)

        full_parts: list[str] = []
        async for sentence in self._agentic_loop_stream(messages):
            full_parts.append(sentence)
            yield sentence

        full_response = " ".join(full_parts)
        self._history.append({"role": "assistant", "content": full_response})
        self._trim_history()
        logger.info(f"DOE stream done: '{full_response}'")

    def clear_history(self):
        self._history.clear()
        logger.info("DOEOrchestrator history cleared")

    # -------------------------------------------------------------------------
    # Non-streaming agentic loop (used by chat())
    # -------------------------------------------------------------------------

    async def _agentic_loop(self, messages: list) -> str:
        for round_num in range(MAX_TOOL_ROUNDS):
            call_kwargs: dict[str, Any] = dict(
                model=config.claude_model,
                max_tokens=config.claude_max_tokens,
                messages=messages,
            )
            if self._tools:
                call_kwargs["tools"] = self._tools
                call_kwargs["tool_choice"] = "auto"

            api_response = await self.client.chat.completions.create(**call_kwargs)
            choice = api_response.choices[0]
            finish_reason = choice.finish_reason
            logger.debug(f"DOE round {round_num + 1}: finish_reason={finish_reason}")

            if finish_reason == "stop":
                return choice.message.content or ""

            if finish_reason == "tool_calls":
                tool_calls_payload = [
                    {
                        "id": tc.id,
                        "type": "function",
                        "function": {
                            "name": tc.function.name,
                            "arguments": tc.function.arguments,
                        },
                    }
                    for tc in choice.message.tool_calls
                ]
                messages.append({
                    "role": "assistant",
                    "content": choice.message.content,
                    "tool_calls": tool_calls_payload,
                })
                tool_results = await self._execute_tool_calls(choice.message.tool_calls)
                messages.extend(tool_results)
                continue

            logger.warning(f"Unexpected finish_reason: {finish_reason}")
            return choice.message.content or ""

        logger.error("DOE loop hit MAX_TOOL_ROUNDS")
        return "Sorry, I got stuck trying to complete that. Please try again."

    # -------------------------------------------------------------------------
    # Streaming agentic loop (used by chat_stream())
    # -------------------------------------------------------------------------

    async def _agentic_loop_stream(self, messages: list) -> AsyncGenerator[str, None]:
        """
        Streaming variant of the agentic loop.

        - Tool-call rounds: accumulates the full stream to collect tool args,
          then executes tools and loops.
        - Final text round: yields complete sentences as tokens arrive so TTS
          can begin immediately without waiting for the full response.
        """
        for round_num in range(MAX_TOOL_ROUNDS):
            call_kwargs: dict[str, Any] = dict(
                model=config.claude_model,
                max_tokens=config.claude_max_tokens,
                messages=messages,
                stream=True,
            )
            if self._tools:
                call_kwargs["tools"] = self._tools
                call_kwargs["tool_choice"] = "auto"

            text_buf = ""
            # index -> {"id": str, "name": str, "arguments": str}
            tool_calls_acc: dict[int, dict] = {}
            finish_reason: str | None = None

            stream = await self.client.chat.completions.create(**call_kwargs)
            async for chunk in stream:
                if not chunk.choices:
                    continue
                delta = chunk.choices[0].delta
                fr = chunk.choices[0].finish_reason
                if fr:
                    finish_reason = fr

                # Accumulate streaming tool-call fragments
                if delta.tool_calls:
                    for tc in delta.tool_calls:
                        entry = tool_calls_acc.setdefault(
                            tc.index, {"id": "", "name": "", "arguments": ""}
                        )
                        if tc.id:
                            entry["id"] = tc.id
                        if tc.function:
                            entry["name"] += tc.function.name or ""
                            entry["arguments"] += tc.function.arguments or ""

                # Accumulate text and yield complete sentences immediately
                if delta.content:
                    text_buf += delta.content
                    while True:
                        sentence, text_buf = _extract_sentence(text_buf)
                        if sentence:
                            yield sentence
                        else:
                            break

            # --- End of stream for this round ---

            if finish_reason == "stop":
                # Flush any remaining text that didn't end with a punctuation marker
                if text_buf.strip():
                    yield text_buf.strip()
                return

            if finish_reason == "tool_calls":
                tool_calls_payload = [
                    {
                        "id": d["id"],
                        "type": "function",
                        "function": {"name": d["name"], "arguments": d["arguments"]},
                    }
                    for _, d in sorted(tool_calls_acc.items())
                ]
                messages.append({
                    "role": "assistant",
                    "content": text_buf or None,
                    "tool_calls": tool_calls_payload,
                })
                tool_results = await self._execute_tool_calls_raw(tool_calls_acc)
                messages.extend(tool_results)
                # Reset accumulators for the next round
                text_buf = ""
                tool_calls_acc = {}
                finish_reason = None
                continue

            # Unknown finish reason — flush buffer
            logger.warning(f"Unexpected finish_reason in stream: {finish_reason}")
            if text_buf.strip():
                yield text_buf.strip()
            elif finish_reason == "length":
                yield "Sorry, my response got cut off. Could you try again?"
            return

        logger.error("DOE stream loop hit MAX_TOOL_ROUNDS")
        yield "Sorry, I got stuck trying to complete that. Please try again."

    # -------------------------------------------------------------------------
    # Tool execution helpers
    # -------------------------------------------------------------------------

    async def _execute_tool_calls(self, tool_calls) -> list[dict]:
        """Execute tool calls from a non-streaming response (SDK model objects)."""
        results: list[dict] = []
        for tc in tool_calls:
            tool_name = tc.function.name
            tool_call_id = tc.id
            try:
                tool_input = json.loads(tc.function.arguments)
            except json.JSONDecodeError:
                tool_input = {}
            logger.info(f"Executing tool: {tool_name} with input: {tool_input}")
            script_result = await run_script(tool_name, tool_input)
            display = script_result.get("display", "")
            if display and self._send_state:
                await self._send_state(display)
            if tool_name == "set_timer" and "error" not in script_result and self._timer_callback:
                await self._timer_callback(float(script_result["seconds"]))
            results.append({
                "role": "tool",
                "tool_call_id": tool_call_id,
                "content": json.dumps(script_result),
            })
        return results

    async def _execute_tool_calls_raw(
        self, tool_calls_acc: dict[int, dict]
    ) -> list[dict]:
        """Execute tool calls accumulated from a streaming response (plain dicts)."""
        results: list[dict] = []
        for _, entry in sorted(tool_calls_acc.items()):
            tool_name = entry["name"]
            tool_call_id = entry["id"]
            try:
                tool_input = json.loads(entry["arguments"])
            except json.JSONDecodeError:
                tool_input = {}
            logger.info(f"Executing tool: {tool_name} with input: {tool_input}")
            script_result = await run_script(tool_name, tool_input)
            display = script_result.get("display", "")
            if display and self._send_state:
                await self._send_state(display)
            if tool_name == "set_timer" and "error" not in script_result and self._timer_callback:
                await self._timer_callback(float(script_result["seconds"]))
            results.append({
                "role": "tool",
                "tool_call_id": tool_call_id,
                "content": json.dumps(script_result),
            })
        return results

    # -------------------------------------------------------------------------
    # History management
    # -------------------------------------------------------------------------

    def _trim_history(self):
        max_turns = config.claude_history_turns
        if max_turns <= 0:
            self._history.clear()
            return
        max_messages = max_turns * 2
        if len(self._history) > max_messages:
            self._history = self._history[-max_messages:]
