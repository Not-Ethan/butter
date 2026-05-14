import asyncio

from butter.intake.orchestrator import ExtractionInput, IntakeOrchestrator
from butter.models.document import DocumentKind
from butter.schemas.deal import Deal, DealFacts, Property, Terms


class _FakeClassifier:
    def __init__(self, kinds: dict[str, DocumentKind]):
        self._kinds = kinds
        self.classify_calls = 0

    async def classify(self, content_blocks):
        self.classify_calls += 1
        text = content_blocks[0]["text"]
        kind = self._kinds.get(text, DocumentKind.UNKNOWN)
        return type("R", (), {"kind": kind, "confidence": 0.9})()


class _FakeExtractor:
    def __init__(self, results: dict[DocumentKind, DealFacts]):
        self._results = results
        self.extract_calls = 0

    async def extract(self, kind, content_blocks):
        self.extract_calls += 1
        await asyncio.sleep(0.01)
        return self._results[kind]


async def test_orchestrator_classifies_and_extracts_in_parallel():
    classifier = _FakeClassifier(
        kinds={
            "MLS listing": DocumentKind.MLS_LISTING,
            "Pre-approval": DocumentKind.PRE_APPROVAL,
        }
    )
    facts_a = DealFacts(
        parties=Deal.Parties(),
        property=Property(address="123 Main St", county="Montgomery"),
    )
    facts_b = DealFacts(
        parties=Deal.Parties(),
        terms=Terms(down_payment=130_000),
    )
    extractor = _FakeExtractor(
        {DocumentKind.MLS_LISTING: facts_a, DocumentKind.PRE_APPROVAL: facts_b}
    )

    orchestrator = IntakeOrchestrator(classifier=classifier, extractor=extractor)
    results = await orchestrator.run(
        inputs=[
            ExtractionInput(doc_id="doc_a", content_blocks=[{"type": "text", "text": "MLS listing"}]),
            ExtractionInput(doc_id="doc_b", content_blocks=[{"type": "text", "text": "Pre-approval"}]),
        ]
    )

    assert len(results) == 2
    by_id = {r.doc_id: r for r in results}
    assert by_id["doc_a"].kind == DocumentKind.MLS_LISTING
    assert by_id["doc_a"].facts.property.address == "123 Main St"
    assert by_id["doc_b"].facts.terms.down_payment == 130_000
    assert classifier.classify_calls == 2
    assert extractor.extract_calls == 2


async def test_orchestrator_propagates_exceptions():
    class _BrokenClassifier:
        async def classify(self, content_blocks):
            raise RuntimeError("classifier exploded")

    class _NeverExtractor:
        async def extract(self, kind, content_blocks):
            raise AssertionError("should not be called")

    orchestrator = IntakeOrchestrator(
        classifier=_BrokenClassifier(),
        extractor=_NeverExtractor(),
    )
    import pytest
    with pytest.raises(RuntimeError, match="classifier exploded"):
        await orchestrator.run(
            [ExtractionInput(doc_id="d1", content_blocks=[{"type": "text", "text": "x"}])]
        )


async def test_empty_inputs_returns_empty():
    classifier = _FakeClassifier(kinds={})
    extractor = _FakeExtractor(results={})
    orch = IntakeOrchestrator(classifier=classifier, extractor=extractor)
    results = await orch.run(inputs=[])
    assert results == []
    assert classifier.classify_calls == 0
    assert extractor.extract_calls == 0
