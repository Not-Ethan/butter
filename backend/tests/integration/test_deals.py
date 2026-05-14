from collections.abc import AsyncIterator

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from butter.auth import ClerkUser, require_user
from butter.db import get_session
from butter.main import create_app
from butter.schemas.deal import (
    Deal,
    Party,
    PartyRole,
    Property,
    Provenance,
    Terms,
    FieldProvenance,
)


def test_empty_deal_constructs():
    deal = Deal()
    assert deal.parties.buyers == []
    assert deal.property is None
    assert deal.terms is None
    assert deal.situation_flags == {}


def test_deal_with_party_and_provenance():
    deal = Deal(
        parties=Deal.Parties(
            buyers=[Party(role=PartyRole.BUYER, name="John Smith")],
        ),
        property=Property(address="123 Main St", county="Montgomery", year_built=1970),
        terms=Terms(price=650_000, financing_type="conventional"),
        situation_flags={"hoa": True, "pre_1978": True},
        provenance=Provenance(
            fields={
                "property.year_built": FieldProvenance(
                    source_doc_id="doc_1",
                    extracted_value=1970,
                    confidence=0.92,
                )
            }
        ),
    )
    assert deal.property.year_built == 1970
    assert deal.situation_flags["pre_1978"] is True
    assert deal.provenance.fields["property.year_built"].confidence == 0.92


def _app_with(
    engine: AsyncEngine, *, user: ClerkUser | None = None
):
    """Create a test app with overridden get_session + optional fake auth."""
    factory = async_sessionmaker(engine, expire_on_commit=False)

    async def _session_override() -> AsyncIterator[AsyncSession]:
        async with factory() as session:
            yield session

    app = create_app()
    app.dependency_overrides[get_session] = _session_override
    if user is not None:
        app.dependency_overrides[require_user] = lambda: user
    return app


@pytest.fixture
def authed_user() -> ClerkUser:
    return ClerkUser(clerk_user_id="user_1", email="agent@example.com")


async def test_create_and_get_deal(db_engine, authed_user):
    app = _app_with(db_engine, user=authed_user)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        create = await client.post("/deals", json={})
        assert create.status_code == 201
        deal_id = create.json()["id"]

        get = await client.get(f"/deals/{deal_id}")
        assert get.status_code == 200
        body = get.json()
        assert body["id"] == deal_id
        assert body["deal"]["parties"]["buyers"] == []


async def test_get_deal_returns_404_for_other_owner(db_engine, authed_user):
    app = _app_with(db_engine, user=authed_user)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        deal_id = (await client.post("/deals", json={})).json()["id"]

    other_user = ClerkUser(clerk_user_id="user_2", email="other@example.com")
    app_other = _app_with(db_engine, user=other_user)
    transport = ASGITransport(app=app_other)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.get(f"/deals/{deal_id}")
    assert resp.status_code == 404


async def test_unauthenticated_request_is_rejected(db_engine):
    # Override get_session but NOT require_user — the real auth dependency runs.
    app = _app_with(db_engine, user=None)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.post("/deals", json={})
    assert resp.status_code == 401
