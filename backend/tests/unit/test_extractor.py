import json
from pathlib import Path

from butter.intake.extractor import DealFactsExtractor
from butter.llm.client import ToolCall
from butter.models.document import DocumentKind

FIXTURES = Path(__file__).resolve().parent.parent / "fixtures" / "responses"


class _FakeLLM:
    def __init__(self, tool_call: ToolCall):
        self._tool_call = tool_call
        self.last_kwargs = None

    async def call_with_tool(self, **kwargs):
        self.last_kwargs = kwargs
        return self._tool_call


async def test_extracts_partial_dealfacts_from_pre_approval():
    payload = json.loads((FIXTURES / "extract_pre_approval.json").read_text())
    llm = _FakeLLM(ToolCall(name="extract_deal_facts", input=payload))
    extractor = DealFactsExtractor(llm=llm)

    facts = await extractor.extract(
        kind=DocumentKind.PRE_APPROVAL,
        content_blocks=[{"type": "text", "text": "Acme Mortgage pre-approval ..."}],
    )

    assert facts.parties.buyers[0].name == "Jane Doe"
    assert facts.parties.lender.name == "Acme Mortgage"
    assert facts.terms.down_payment == 130_000
    assert facts.terms.financing_type == "conventional"
    assert facts.confidences["parties.lender.name"] == 0.97


async def test_system_prompt_includes_doc_kind():
    llm = _FakeLLM(ToolCall(name="extract_deal_facts", input={"parties": {}}))
    await DealFactsExtractor(llm=llm).extract(
        kind=DocumentKind.MLS_LISTING,
        content_blocks=[{"type": "text", "text": "Sample MLS"}],
    )
    assert "mls_listing" in llm.last_kwargs["system"]
    assert llm.last_kwargs["cache_system"] is True


async def test_extract_handles_empty_payload():
    llm = _FakeLLM(ToolCall(name="extract_deal_facts", input={}))
    facts = await DealFactsExtractor(llm=llm).extract(
        kind=DocumentKind.OTHER,
        content_blocks=[{"type": "text", "text": "x"}],
    )
    assert facts.parties.buyers == []
    assert facts.property is None
    assert facts.terms is None
