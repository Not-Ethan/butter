import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from butter.llm.client import LLMClient, LLMError, ToolCall

FIXTURES = Path(__file__).resolve().parent.parent / "fixtures" / "responses"


class _FakeAnthropic:
    """Async fake of the AsyncAnthropic client."""

    def __init__(self, response):
        self._response = response
        self.last_payload = None

    class _Messages:
        def __init__(self, parent):
            self._parent = parent

        async def create(self, **kwargs):
            self._parent.last_payload = kwargs
            return self._parent._response

    @property
    def messages(self):
        return self._Messages(self)


def _build_fake_response(payload_path: Path):
    raw = json.loads(payload_path.read_text())
    resp = SimpleNamespace()
    resp.content = [
        SimpleNamespace(type="tool_use", name=b["name"], input=b["input"])
        for b in raw["content"]
    ]
    resp.usage = SimpleNamespace(**raw["usage"])
    return resp


async def test_tool_call_extraction_from_response():
    fake_response = _build_fake_response(FIXTURES / "classifier_pre_approval.json")
    fake = _FakeAnthropic(fake_response)
    client = LLMClient(api_key="test", _anthropic=fake)
    result = await client.call_with_tool(
        system="You are a classifier.",
        user_content=[{"type": "text", "text": "Sample doc"}],
        tool={"name": "classify_document", "description": "", "input_schema": {}},
        cache_system=True,
    )
    assert isinstance(result, ToolCall)
    assert result.name == "classify_document"
    assert result.input == {"kind": "pre_approval", "confidence": 0.97}


async def test_system_prompt_is_marked_for_caching():
    fake_response = _build_fake_response(FIXTURES / "classifier_pre_approval.json")
    fake = _FakeAnthropic(fake_response)
    client = LLMClient(api_key="test", _anthropic=fake)
    await client.call_with_tool(
        system="big cached system prompt",
        user_content=[{"type": "text", "text": "x"}],
        tool={"name": "t", "description": "", "input_schema": {}},
        cache_system=True,
    )

    sys_field = fake.last_payload["system"]
    assert isinstance(sys_field, list)
    assert sys_field[0]["cache_control"] == {"type": "ephemeral"}


async def test_cache_system_false_passes_plain_string():
    fake_response = _build_fake_response(FIXTURES / "classifier_pre_approval.json")
    fake = _FakeAnthropic(fake_response)
    client = LLMClient(api_key="test", _anthropic=fake)
    await client.call_with_tool(
        system="plain prompt",
        user_content=[{"type": "text", "text": "x"}],
        tool={"name": "t", "description": "", "input_schema": {}},
        cache_system=False,
    )
    assert fake.last_payload["system"] == "plain prompt"


async def test_raises_llm_error_when_no_tool_use_block():
    resp = SimpleNamespace(
        content=[SimpleNamespace(type="text", text="some text")],
        usage=SimpleNamespace(input_tokens=10, output_tokens=10),
    )
    client = LLMClient(api_key="test", _anthropic=_FakeAnthropic(resp))
    with pytest.raises(LLMError, match="no tool_use block"):
        await client.call_with_tool(
            system="x",
            user_content=[{"type": "text", "text": "y"}],
            tool={"name": "t", "description": "", "input_schema": {}},
        )
