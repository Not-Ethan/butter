import asyncio
from dataclasses import dataclass

from butter.intake.classifier import DocumentClassifier
from butter.intake.extractor import DealFactsExtractor
from butter.models.document import DocumentKind
from butter.schemas.deal import DealFacts


@dataclass(frozen=True)
class ExtractionInput:
    doc_id: str
    content_blocks: list[dict]


@dataclass(frozen=True)
class ExtractionResult:
    doc_id: str
    kind: DocumentKind
    facts: DealFacts


class IntakeOrchestrator:
    def __init__(
        self,
        classifier: DocumentClassifier,
        extractor: DealFactsExtractor,
    ) -> None:
        self._classifier = classifier
        self._extractor = extractor

    async def _one(self, item: ExtractionInput) -> ExtractionResult:
        cls = await self._classifier.classify(item.content_blocks)
        facts = await self._extractor.extract(
            kind=cls.kind, content_blocks=item.content_blocks
        )
        return ExtractionResult(doc_id=item.doc_id, kind=cls.kind, facts=facts)

    async def run(self, inputs: list[ExtractionInput]) -> list[ExtractionResult]:
        """Run classify + extract for each input concurrently.

        Uses asyncio.TaskGroup so a single failure cancels sibling tasks
        rather than orphaning them. When exactly one task fails the original
        exception is re-raised; multiple failures surface as the underlying
        ExceptionGroup.
        """
        if not inputs:
            return []

        try:
            async with asyncio.TaskGroup() as tg:
                tasks = [tg.create_task(self._one(i)) for i in inputs]
        except* Exception as eg:
            if len(eg.exceptions) == 1:
                raise eg.exceptions[0] from None
            raise
        return [t.result() for t in tasks]
