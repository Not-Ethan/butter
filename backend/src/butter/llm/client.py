from dataclasses import dataclass
from typing import Any

import anthropic

DEFAULT_MODEL = "claude-sonnet-4-6"


class LLMError(Exception):
    """Raised when an LLM call returns an unusable response."""


@dataclass(frozen=True)
class ToolCall:
    name: str
    input: dict[str, Any]


class LLMClient:
    def __init__(
        self,
        api_key: str,
        model: str = DEFAULT_MODEL,
        _anthropic: Any | None = None,
    ) -> None:
        self._model = model
        self._client = _anthropic or anthropic.AsyncAnthropic(api_key=api_key)

    async def call_with_tool(
        self,
        *,
        system: str,
        user_content: list[dict[str, Any]],
        tool: dict[str, Any],
        cache_system: bool = True,
        max_tokens: int = 2048,
    ) -> ToolCall:
        if cache_system:
            system_field: list[dict[str, Any]] | str = [
                {
                    "type": "text",
                    "text": system,
                    "cache_control": {"type": "ephemeral"},
                }
            ]
        else:
            system_field = system

        response = await self._client.messages.create(
            model=self._model,
            max_tokens=max_tokens,
            system=system_field,
            tools=[tool],
            tool_choice={"type": "tool", "name": tool["name"]},
            messages=[{"role": "user", "content": user_content}],
        )

        for block in response.content:
            if getattr(block, "type", None) == "tool_use":
                return ToolCall(name=block.name, input=dict(block.input))
        raise LLMError("model returned no tool_use block")
