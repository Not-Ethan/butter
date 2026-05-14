from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from butter.auth import ClerkUser, require_user
from butter.db import make_engine, make_sessionmaker
from butter.models import DealRow
from butter.schemas.deal import Deal

router = APIRouter(prefix="/deals", tags=["deals"])

# Module-level sessionmaker; tests monkeypatch this for isolation.
session_factory: async_sessionmaker[AsyncSession] = make_sessionmaker(make_engine())


@router.post("", status_code=201)
async def create_deal(user: ClerkUser = Depends(require_user)) -> dict:
    async with session_factory() as session:
        row = DealRow(
            owner_user_id=user.clerk_user_id, payload=Deal().model_dump(mode="json")
        )
        session.add(row)
        await session.commit()
        await session.refresh(row)
        return {"id": row.id}


@router.get("/{deal_id}")
async def get_deal(deal_id: str, user: ClerkUser = Depends(require_user)) -> dict:
    async with session_factory() as session:
        row = await session.get(DealRow, deal_id)
        if row is None or row.owner_user_id != user.clerk_user_id:
            raise HTTPException(status.HTTP_404_NOT_FOUND)
        return {"id": row.id, "deal": row.payload}
