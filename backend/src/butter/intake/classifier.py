from dataclasses import dataclass

from butter.llm.client import LLMClient
from butter.llm.prompts import CLASSIFIER_PROMPT
from butter.models.document import DocumentKind

_TOOL = {
    "name": "classify_document",
    "description": "Classify the uploaded document.",
    "input_schema": {
        "type": "object",
        "properties": {
            "kind": {
                "type": "string",
                "enum": [k.value for k in DocumentKind if k != DocumentKind.UNKNOWN],
            },
            "confidence": {"type": "number", "minimum": 0.0, "maximum": 1.0},
        },
        "required": ["kind", "confidence"],
    },
}


@dataclass(frozen=True)
class ClassificationResult:
    kind: DocumentKind
    confidence: float


class DocumentClassifier:
    def __init__(self, llm: LLMClient) -> None:
        self._llm = llm

    async def classify(self, content_blocks: list[dict]) -> ClassificationResult:
        call = await self._llm.call_with_tool(
            system=CLASSIFIER_PROMPT,
            user_content=content_blocks,
            tool=_TOOL,
            cache_system=True,
        )
        kind_str = call.input.get("kind", "")
        try:
            kind = DocumentKind(kind_str)
        except ValueError:
            kind = DocumentKind.UNKNOWN
        raw_conf = float(call.input.get("confidence", 0.0))
        confidence = max(0.0, min(1.0, raw_conf))
        return ClassificationResult(kind=kind, confidence=confidence)
