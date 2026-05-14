from butter.intake.classifier import DocumentClassifier
from butter.llm.client import ToolCall
from butter.models.document import DocumentKind


class _FakeLLM:
    def __init__(self, tool_call: ToolCall):
        self._tool_call = tool_call
        self.last_kwargs = None

    async def call_with_tool(self, **kwargs):
        self.last_kwargs = kwargs
        return self._tool_call


async def test_classifies_pre_approval():
    llm = _FakeLLM(
        ToolCall(name="classify_document", input={"kind": "pre_approval", "confidence": 0.97})
    )
    classifier = DocumentClassifier(llm=llm)
    result = await classifier.classify(
        content_blocks=[{"type": "text", "text": "Loan pre-approval letter ..."}]
    )
    assert result.kind == DocumentKind.PRE_APPROVAL
    assert result.confidence == 0.97
    assert llm.last_kwargs["cache_system"] is True


async def test_unknown_kind_falls_back_to_unknown():
    llm = _FakeLLM(
        ToolCall(name="classify_document", input={"kind": "alien_artifact", "confidence": 0.4})
    )
    classifier = DocumentClassifier(llm=llm)
    result = await classifier.classify(content_blocks=[{"type": "text", "text": "?"}])
    assert result.kind == DocumentKind.UNKNOWN


async def test_missing_kind_falls_back_to_unknown():
    llm = _FakeLLM(
        ToolCall(name="classify_document", input={"confidence": 0.5})
    )
    classifier = DocumentClassifier(llm=llm)
    result = await classifier.classify(content_blocks=[{"type": "text", "text": "?"}])
    assert result.kind == DocumentKind.UNKNOWN


async def test_out_of_range_confidence_is_clamped():
    high = _FakeLLM(
        ToolCall(name="classify_document", input={"kind": "mls_listing", "confidence": 1.5})
    )
    low = _FakeLLM(
        ToolCall(name="classify_document", input={"kind": "mls_listing", "confidence": -0.2})
    )
    assert (
        await DocumentClassifier(llm=high).classify(
            content_blocks=[{"type": "text", "text": "x"}]
        )
    ).confidence == 1.0
    assert (
        await DocumentClassifier(llm=low).classify(
            content_blocks=[{"type": "text", "text": "x"}]
        )
    ).confidence == 0.0
