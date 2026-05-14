from butter.intake.tiebreaker import CosmeticTiebreaker
from butter.llm.client import ToolCall
from butter.schemas.deal import Deal, FieldProvenance, Provenance


class _FakeLLM:
    def __init__(self, decision):
        self._decision = decision

    async def call_with_tool(self, **kwargs):
        return ToolCall(name="resolve_variant", input=self._decision)


async def test_resolves_name_variant():
    deal = Deal()
    deal.provenance = Provenance(
        fields={
            "parties.buyers[0]": FieldProvenance(
                source_doc_id=None,
                extracted_value=None,
                confidence=0.0,
                conflicts=[
                    {"source_doc_id": "doc_a", "value": {"role": "buyer", "name": "John Smith"}, "confidence": 0.9},
                    {"source_doc_id": "doc_b", "value": {"role": "buyer", "name": "Jonathan Q. Smith"}, "confidence": 0.85},
                ],
            )
        }
    )

    llm = _FakeLLM(
        {
            "kind": "cosmetic_resolved",
            "winning_source_doc_id": "doc_b",
            "reason": "longer, fully-spelled name preferred over short form",
        }
    )

    tb = CosmeticTiebreaker(llm=llm, eligible_paths={"parties.buyers[0]"})
    resolved = await tb.resolve(deal)

    field = resolved.provenance.fields["parties.buyers[0]"]
    assert field.source_doc_id == "doc_b"
    assert field.extracted_value["name"] == "Jonathan Q. Smith"
    assert field.conflicts == []


async def test_substantive_conflict_left_unresolved():
    deal = Deal()
    deal.provenance = Provenance(
        fields={
            "terms.price": FieldProvenance(
                source_doc_id=None,
                extracted_value=None,
                confidence=0.0,
                conflicts=[
                    {"source_doc_id": "doc_a", "value": 650_000, "confidence": 0.9},
                    {"source_doc_id": "doc_b", "value": 655_000, "confidence": 0.9},
                ],
            )
        }
    )

    llm = _FakeLLM({"kind": "substantive_unresolved", "winning_source_doc_id": None, "reason": ""})
    tb = CosmeticTiebreaker(llm=llm, eligible_paths={"terms.price"})
    resolved = await tb.resolve(deal)

    field = resolved.provenance.fields["terms.price"]
    assert field.extracted_value is None
    assert len(field.conflicts) == 2


async def test_unmapped_eligible_path_is_skipped():
    deal = Deal()
    deal.provenance = Provenance(
        fields={
            "terms.price": FieldProvenance(
                conflicts=[
                    {"source_doc_id": "doc_a", "value": 1, "confidence": 0.5},
                    {"source_doc_id": "doc_b", "value": 2, "confidence": 0.5},
                ],
            )
        }
    )
    # Default eligible set does NOT include terms.price
    tb = CosmeticTiebreaker(llm=_FakeLLM({"kind": "cosmetic_resolved", "winning_source_doc_id": "doc_a", "reason": ""}))
    resolved = await tb.resolve(deal)
    # Should be left untouched
    assert resolved.provenance.fields["terms.price"].extracted_value is None
    assert len(resolved.provenance.fields["terms.price"].conflicts) == 2
