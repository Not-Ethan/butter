from collections.abc import AsyncIterator

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from butter.auth import ClerkUser, require_user
from butter.db import get_session
from butter.intake.orchestrator import ExtractionResult
from butter.main import create_app
from butter.models.document import DocumentKind
from butter.routes.documents import (
    get_orchestrator,
    get_put_artifact,
    get_tiebreaker,
)
from butter.schemas.deal import DealFacts, Party, PartyRole, Property, Terms


class _StubOrchestrator:
    async def run(self, inputs):
        outputs = []
        for i in inputs:
            text = i.content_blocks[0]["text"]
            if "MLS" in text:
                facts = DealFacts(property=Property(address="123 Main St", county="Montgomery"))
                outputs.append(
                    ExtractionResult(doc_id=i.doc_id, kind=DocumentKind.MLS_LISTING, facts=facts)
                )
            else:
                facts = DealFacts()
                facts.parties.buyers = [Party(role=PartyRole.BUYER, name="Jane Doe")]
                facts.terms = Terms(price=650_000, financing_type="conventional")
                outputs.append(
                    ExtractionResult(doc_id=i.doc_id, kind=DocumentKind.PRE_APPROVAL, facts=facts)
                )
        return outputs


class _NoopTiebreaker:
    async def resolve(self, deal):
        return deal


def _app_with(engine, user: ClerkUser):
    factory = async_sessionmaker(engine, expire_on_commit=False)

    async def _session_override() -> AsyncIterator[AsyncSession]:
        async with factory() as session:
            yield session

    app = create_app()
    app.dependency_overrides[get_session] = _session_override
    app.dependency_overrides[require_user] = lambda: user
    app.dependency_overrides[get_orchestrator] = lambda: _StubOrchestrator()
    app.dependency_overrides[get_tiebreaker] = lambda: _NoopTiebreaker()
    async def _noop_put(key, body, ct):
        return None

    app.dependency_overrides[get_put_artifact] = lambda: _noop_put
    return app


async def test_intake_endpoint_merges_uploaded_docs(db_engine):
    user = ClerkUser(clerk_user_id="user_1", email="agent@example.com")
    app = _app_with(db_engine, user)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        deal_id = (await client.post("/deals", json={})).json()["id"]

        files = [
            ("artifacts", ("mls.txt", b"MLS listing snippet", "text/plain")),
            ("artifacts", ("preapp.txt", b"pre-approval text", "text/plain")),
        ]
        resp = await client.post(f"/deals/{deal_id}/artifacts", files=files)
        assert resp.status_code == 200

        get = await client.get(f"/deals/{deal_id}")
        deal_payload = get.json()["deal"]

        assert deal_payload["property"]["address"] == "123 Main St"
        assert deal_payload["terms"]["price"] == 650_000
        assert deal_payload["parties"]["buyers"][0]["name"] == "Jane Doe"
        assert deal_payload["situation_flags"].get("gcaar_region") is True
        prov = deal_payload["provenance"]["fields"]
        assert prov["property.address"]["source_doc_id"]
        assert prov["terms.price"]["source_doc_id"]


async def test_intake_returns_404_for_wrong_owner(db_engine):
    owner = ClerkUser(clerk_user_id="user_1", email="a@example.com")
    other = ClerkUser(clerk_user_id="user_2", email="b@example.com")
    app_owner = _app_with(db_engine, owner)
    app_other = _app_with(db_engine, other)
    transport = ASGITransport(app=app_owner)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        deal_id = (await client.post("/deals", json={})).json()["id"]

    transport = ASGITransport(app=app_other)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        files = [("artifacts", ("x.txt", b"x", "text/plain"))]
        resp = await client.post(f"/deals/{deal_id}/artifacts", files=files)
    assert resp.status_code == 404


async def test_intake_rejects_missing_artifacts(db_engine):
    user = ClerkUser(clerk_user_id="user_1", email="agent@example.com")
    app = _app_with(db_engine, user)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        deal_id = (await client.post("/deals", json={})).json()["id"]
        # FastAPI rejects with 422 when the required artifacts form field
        # is missing entirely.
        resp = await client.post(f"/deals/{deal_id}/artifacts")
    assert resp.status_code == 422


async def test_intake_rejects_oversize_artifact(db_engine):
    user = ClerkUser(clerk_user_id="user_1", email="agent@example.com")
    app = _app_with(db_engine, user)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        deal_id = (await client.post("/deals", json={})).json()["id"]
        from butter.routes.documents import MAX_ARTIFACT_BYTES

        big = b"x" * (MAX_ARTIFACT_BYTES + 1)
        files = [("artifacts", ("big.txt", big, "text/plain"))]
        resp = await client.post(f"/deals/{deal_id}/artifacts", files=files)
    assert resp.status_code == 413
