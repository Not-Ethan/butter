from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from butter.config import get_settings


def make_engine(url: str | None = None):
    settings = get_settings()
    return create_async_engine(url or settings.database_url, future=True)


def make_sessionmaker(engine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine, expire_on_commit=False)
