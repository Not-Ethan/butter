import json
from pathlib import Path

from butter.llm.client import LLMClient, ToolCall


class _FakeAnthropic:
    def __init__(self, response):
        self._response = response
        self.last_payload = None

    class _Messages:
        def __init__(self, parent):
            self._parent = parent

        def create(self, **kwargs):
            self._parent.last_payload = kwargs
            return self._parent._response

    @property
    def messages(self):
        return self._Messages(self)


def _build_fake_response(payload_path: str):
    raw = json.loads(Path(payload_path).read_text())
    resp = type("Resp", (), {})()
    resp.content = [
        type("Block", (), {"type": "tool_use", "name": b["name"], "input": b["input"]})()
        for b in raw["content"]
    ]
    resp.usage = type("U", (), raw["usage"])()
    return resp


async def test_tool_call_extraction_from_response():
    fake_response = _build_fake_response(
        "tests/fixtures/responses/classifier_pre_approval.json"
    )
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
    fake_response = _build_fake_response(
        "tests/fixtures/responses/classifier_pre_approval.json"
    )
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
    fake_response = _build_fake_response(
        "tests/fixtures/responses/classifier_pre_approval.json"
    )
    fake = _FakeAnthropic(fake_response)
    client = LLMClient(api_key="test", _anthropic=fake)
    await client.call_with_tool(
        system="plain prompt",
        user_content=[{"type": "text", "text": "x"}],
        tool={"name": "t", "description": "", "input_schema": {}},
        cache_system=False,
    )
    assert fake.last_payload["system"] == "plain prompt"
