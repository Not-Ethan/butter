import base64
import uuid
from typing import Callable, Protocol

from fastapi import APIRouter, Depends, HTTPException, UploadFile, status
from sqlalchemy.ext.asyncio import AsyncSession

from butter.auth import ClerkUser, require_user
from butter.config import get_settings
from butter.db import get_session
from butter.intake.classifier import DocumentClassifier
from butter.intake.extractor import DealFactsExtractor
from butter.intake.merger import merge_partials
from butter.intake.orchestrator import ExtractionInput, IntakeOrchestrator
from butter.intake.tiebreaker import CosmeticTiebreaker
from butter.llm.client import LLMClient
from butter.models import DealRow, Document, DocumentKind
from butter.schemas.deal import Deal
from butter.storage import StorageClient

router = APIRouter(prefix="/deals", tags=["documents"])


class _OrchestratorLike(Protocol):
    async def run(self, inputs: list[ExtractionInput]): ...


class _TiebreakerLike(Protocol):
    async def resolve(self, deal: Deal) -> Deal: ...


def get_storage() -> StorageClient:
    s = get_settings()
    return StorageClient(
        bucket=s.r2_bucket,
        endpoint_url=s.r2_endpoint_url or None,
        access_key_id=s.r2_access_key_id,
        secret_access_key=s.r2_secret_access_key,
    )


# Dependency: a function that uploads bytes to object storage.
PutArtifact = Callable[[str, bytes, str], None]


def get_put_artifact() -> PutArtifact:
    storage = get_storage()

    def _put(key: str, body: bytes, content_type: str) -> None:
        storage.put(key, body, content_type)

    return _put


def get_orchestrator() -> _OrchestratorLike:
    s = get_settings()
    llm = LLMClient(api_key=s.anthropic_api_key, model=s.llm_model)
    return IntakeOrchestrator(
        classifier=DocumentClassifier(llm=llm),
        extractor=DealFactsExtractor(llm=llm),
    )


def get_tiebreaker() -> _TiebreakerLike:
    s = get_settings()
    return CosmeticTiebreaker(
        llm=LLMClient(api_key=s.anthropic_api_key, model=s.llm_model)
    )


def _content_blocks(filename: str, body: bytes, content_type: str) -> list[dict]:
    if content_type.startswith("text/"):
        return [{"type": "text", "text": body.decode("utf-8", errors="replace")}]
    if content_type == "application/pdf":
        return [
            {
                "type": "document",
                "source": {
                    "type": "base64",
                    "media_type": "application/pdf",
                    "data": base64.b64encode(body).decode("ascii"),
                },
            }
        ]
    if content_type.startswith("image/"):
        return [
            {
                "type": "image",
                "source": {
                    "type": "base64",
                    "media_type": content_type,
                    "data": base64.b64encode(body).decode("ascii"),
                },
            }
        ]
    return [{"type": "text", "text": f"[{filename}] (unsupported content-type {content_type})"}]


@router.post("/{deal_id}/artifacts")
async def upload_artifacts(
    deal_id: str,
    artifacts: list[UploadFile],
    user: ClerkUser = Depends(require_user),
    session: AsyncSession = Depends(get_session),
    orchestrator: _OrchestratorLike = Depends(get_orchestrator),
    tiebreaker: _TiebreakerLike = Depends(get_tiebreaker),
    put_artifact: PutArtifact = Depends(get_put_artifact),
) -> dict:
    if not artifacts:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "no artifacts uploaded")

    deal_row = await session.get(DealRow, deal_id)
    if deal_row is None or deal_row.owner_user_id != user.clerk_user_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND)

    inputs: list[ExtractionInput] = []
    for upload in artifacts:
        body = await upload.read()
        ct = upload.content_type or "application/octet-stream"
        key = f"docs/{deal_id}/{uuid.uuid4()}-{upload.filename}"
        put_artifact(key, body, ct)
        doc = Document(
            deal_id=deal_id,
            owner_user_id=user.clerk_user_id,
            kind=DocumentKind.UNKNOWN,
            storage_key=key,
            original_filename=upload.filename or "upload",
            content_type=ct,
            size_bytes=len(body),
        )
        session.add(doc)
        await session.flush()
        inputs.append(
            ExtractionInput(
                doc_id=doc.id,
                content_blocks=_content_blocks(upload.filename or "upload", body, ct),
            )
        )

    results = await orchestrator.run(inputs)
    deal = merge_partials(results)
    deal = await tiebreaker.resolve(deal)

    for r in results:
        doc = await session.get(Document, r.doc_id)
        if doc:
            doc.kind = r.kind

    deal_row.payload = deal.model_dump(mode="json")
    await session.commit()
    return {"id": deal_id, "deal": deal_row.payload}
