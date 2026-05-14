from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from butter.auth import ClerkUser, require_user
from butter.db import get_session
from butter.intake.merger import _assign
from butter.models import DealRow
from butter.schemas.deal import Deal, FieldProvenance

router = APIRouter(prefix="/deals", tags=["deals"])


class OverrideEntry(BaseModel):
    path: str
    value: Any


class DealPatch(BaseModel):
    overrides: list[OverrideEntry]


@router.post("", status_code=201)
async def create_deal(
    user: ClerkUser = Depends(require_user),
    session: AsyncSession = Depends(get_session),
) -> dict:
    row = DealRow(
        owner_user_id=user.clerk_user_id,
        payload=Deal().model_dump(mode="json"),
    )
    session.add(row)
    await session.commit()
    await session.refresh(row)
    return {"id": row.id}


@router.get("/{deal_id}")
async def get_deal(
    deal_id: str,
    user: ClerkUser = Depends(require_user),
    session: AsyncSession = Depends(get_session),
) -> dict:
    row = await session.get(DealRow, deal_id)
    if row is None or row.owner_user_id != user.clerk_user_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND)
    return {"id": row.id, "deal": row.payload}


@router.patch("/{deal_id}")
async def patch_deal(
    deal_id: str,
    patch: DealPatch,
    user: ClerkUser = Depends(require_user),
    session: AsyncSession = Depends(get_session),
) -> dict:
    row = await session.get(DealRow, deal_id)
    if row is None or row.owner_user_id != user.clerk_user_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND)

    deal = Deal.model_validate(row.payload)
    for entry in patch.overrides:
        _assign(deal, entry.path, entry.value)
        prov = deal.provenance.fields.get(entry.path) or FieldProvenance()
        prov.extracted_value = entry.value
        prov.agent_override = True
        prov.confidence = 1.0
        prov.conflicts = []
        prov.source_doc_id = None
        deal.provenance.fields[entry.path] = prov

    row.payload = deal.model_dump(mode="json")
    await session.commit()
    return {"id": deal_id, "deal": row.payload}
