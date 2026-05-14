from collections.abc import AsyncIterator

from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from butter.auth import ClerkUser, require_user
from butter.db import get_session
from butter.main import create_app


def _app(engine, user: ClerkUser):
    factory = async_sessionmaker(engine, expire_on_commit=False)

    async def _session_override() -> AsyncIterator[AsyncSession]:
        async with factory() as session:
            yield session

    app = create_app()
    app.dependency_overrides[get_session] = _session_override
    app.dependency_overrides[require_user] = lambda: user
    return app


async def test_agent_can_override_a_field(db_engine):
    user = ClerkUser(clerk_user_id="user_1", email="agent@example.com")
    app = _app(db_engine, user)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        deal_id = (await client.post("/deals", json={})).json()["id"]

        patch = await client.patch(
            f"/deals/{deal_id}",
            json={"overrides": [{"path": "property.address", "value": "456 Oak Ave"}]},
        )
        assert patch.status_code == 200

        deal_payload = (await client.get(f"/deals/{deal_id}")).json()["deal"]
        assert deal_payload["property"]["address"] == "456 Oak Ave"
        prov = deal_payload["provenance"]["fields"]["property.address"]
        assert prov["agent_override"] is True
        assert prov["extracted_value"] == "456 Oak Ave"
        assert prov["confidence"] == 1.0


async def test_patch_returns_404_for_wrong_owner(db_engine):
    owner = ClerkUser(clerk_user_id="user_1", email="a@example.com")
    other = ClerkUser(clerk_user_id="user_2", email="b@example.com")
    app_owner = _app(db_engine, owner)
    app_other = _app(db_engine, other)

    transport = ASGITransport(app=app_owner)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        deal_id = (await client.post("/deals", json={})).json()["id"]

    transport = ASGITransport(app=app_other)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.patch(
            f"/deals/{deal_id}",
            json={"overrides": [{"path": "property.address", "value": "X"}]},
        )
    assert resp.status_code == 404


async def test_patch_overrides_terms_price(db_engine):
    user = ClerkUser(clerk_user_id="user_1", email="agent@example.com")
    app = _app(db_engine, user)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        deal_id = (await client.post("/deals", json={})).json()["id"]
        resp = await client.patch(
            f"/deals/{deal_id}",
            json={"overrides": [{"path": "terms.price", "value": 645000}]},
        )
        assert resp.status_code == 200
        deal = resp.json()["deal"]
        assert deal["terms"]["price"] == 645000
        assert deal["provenance"]["fields"]["terms.price"]["agent_override"] is True
