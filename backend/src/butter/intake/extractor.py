from butter.llm.client import LLMClient
from butter.llm.prompts import DEAL_SCHEMA_PRIMER
from butter.models.document import DocumentKind
from butter.schemas.deal import DealFacts

_TOOL = {
    "name": "extract_deal_facts",
    "description": "Extract a partial DealFacts record from one document.",
    "input_schema": {
        "type": "object",
        "additionalProperties": True,
        "properties": {
            "parties": {"type": "object"},
            "property": {"type": ["object", "null"]},
            "terms": {"type": ["object", "null"]},
            "situation_flags": {"type": "object"},
            "confidences": {"type": "object"},
        },
    },
}


class DealFactsExtractor:
    def __init__(self, llm: LLMClient) -> None:
        self._llm = llm

    async def extract(
        self,
        kind: DocumentKind,
        content_blocks: list[dict],
    ) -> DealFacts:
        system = (
            DEAL_SCHEMA_PRIMER
            + f"\n\nThe document type is: {kind.value}.\n"
            + "Return only fields evidenced by the document. Use the tool."
        )
        call = await self._llm.call_with_tool(
            system=system,
            user_content=content_blocks,
            tool=_TOOL,
            cache_system=True,
            max_tokens=2048,
        )
        return DealFacts.model_validate(call.input)
