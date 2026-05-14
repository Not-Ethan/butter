from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from butter.auth import ClerkUser, require_user
from butter.db import get_session
from butter.models import DealRow
from butter.schemas.deal import Deal

router = APIRouter(prefix="/deals", tags=["deals"])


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
