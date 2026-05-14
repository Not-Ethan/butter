from butter.intake.merger import _assign
from butter.llm.client import LLMClient
from butter.schemas.deal import Deal, FieldProvenance, Party

_DEFAULT_ELIGIBLE = frozenset(
    {
        "parties.buyers[0]",
        "parties.buyers[1]",
        "parties.sellers[0]",
        "parties.sellers[1]",
        "parties.buyer_agent",
        "parties.listing_agent",
        "parties.lender",
        "property.address",
    }
)

_PROMPT = """
You resolve cosmetic differences between two extracted values for the same
field across source documents. Examples of cosmetic differences: "John" vs
"Jonathan", "123 Main St" vs "123 Main Street", "Jane Doe" vs "Mrs. Jane Doe".

Substantive differences are NEVER cosmetic. Examples of substantive:
different dollar amounts, different dates, different addresses (different
streets/cities), different emails.

If cosmetic, pick the source doc whose value should win (prefer the more
complete / formal one). If substantive or you're unsure, mark unresolved.
""".strip()


_TOOL = {
    "name": "resolve_variant",
    "description": "Decide whether a multi-source conflict is cosmetic and pick a winner if so.",
    "input_schema": {
        "type": "object",
        "properties": {
            "kind": {"type": "string", "enum": ["cosmetic_resolved", "substantive_unresolved"]},
            "winning_source_doc_id": {"type": ["string", "null"]},
            "reason": {"type": "string"},
        },
        "required": ["kind", "winning_source_doc_id", "reason"],
    },
}


class CosmeticTiebreaker:
    def __init__(self, llm: LLMClient, eligible_paths: set[str] | None = None) -> None:
        self._llm = llm
        self._eligible = frozenset(eligible_paths) if eligible_paths else _DEFAULT_ELIGIBLE

    async def resolve(self, deal: Deal) -> Deal:
        for path, prov in deal.provenance.fields.items():
            if path not in self._eligible:
                continue
            if len(prov.conflicts) < 2:
                continue
            decision = await self._llm.call_with_tool(
                system=_PROMPT,
                user_content=[
                    {
                        "type": "text",
                        "text": f"Field path: {path}\nConflicts: {prov.conflicts}",
                    }
                ],
                tool=_TOOL,
                cache_system=True,
            )
            if decision.input.get("kind") != "cosmetic_resolved":
                continue
            winner_doc = decision.input.get("winning_source_doc_id")
            winner = next(
                (c for c in prov.conflicts if c["source_doc_id"] == winner_doc), None
            )
            if not winner:
                continue
            deal.provenance.fields[path] = FieldProvenance(
                source_doc_id=winner["source_doc_id"],
                extracted_value=winner["value"],
                confidence=float(winner.get("confidence", 0.5)),
                conflicts=[],
            )
            _assign(deal, path, _coerce(path, winner["value"]))
        return deal


def _coerce(path: str, value):
    if path.startswith("parties.") and isinstance(value, dict):
        return Party.model_validate(value)
    return value
