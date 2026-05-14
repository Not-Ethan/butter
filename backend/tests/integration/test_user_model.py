from sqlalchemy.ext.asyncio import AsyncSession

from butter.models.user import User


async def test_user_can_be_persisted(db_session: AsyncSession):
    user = User(clerk_user_id="user_abc", email="agent@example.com")
    db_session.add(user)
    await db_session.commit()
    await db_session.refresh(user)

    assert user.id is not None
    assert user.created_at is not None
    assert user.clerk_user_id == "user_abc"
