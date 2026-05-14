from collections.abc import AsyncIterator
from pathlib import Path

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

FIXTURES = Path(__file__).resolve().parent.parent / "fixtures" / "docs"


class _ScriptedOrchestrator:
    async def run(self, inputs):
        out = []
        for i in inputs:
            text = i.content_blocks[0]["text"]
            if "MRIS" in text:
                facts = DealFacts(
                    property=Property(
                        address="123 Main Street",
                        county="Montgomery",
                        type="SFR",
                        year_built=1972,
                        hoa_name="Bethesda Greens HOA",
                    ),
                    terms=Terms(price=649_900),
                    situation_flags={"hoa": True},
                    confidences={"property.address": 0.95, "terms.price": 0.95},
                )
                facts.parties.listing_agent = Party(
                    role=PartyRole.LISTING_AGENT,
                    name="Sarah Klein",
                    email="sarah@longfoster.com",
                    company="Long & Foster",
                )
                out.append(
                    ExtractionResult(doc_id=i.doc_id, kind=DocumentKind.MLS_LISTING, facts=facts)
                )
            else:
                facts = DealFacts(
                    terms=Terms(financing_type="conventional", down_payment=130_000),
                    confidences={"terms.financing_type": 0.95},
                )
                facts.parties.buyers = [
                    Party(role=PartyRole.BUYER, name="Jane Doe", email="jane.doe@example.com")
                ]
                facts.parties.lender = Party(
                    role=PartyRole.LENDER, name="Acme Mortgage", company="Acme Mortgage"
                )
                out.append(
                    ExtractionResult(doc_id=i.doc_id, kind=DocumentKind.PRE_APPROVAL, facts=facts)
                )
        return out


class _NoopTiebreaker:
    async def resolve(self, deal):
        return deal


def _app(engine, user: ClerkUser):
    factory = async_sessionmaker(engine, expire_on_commit=False)

    async def _session_override() -> AsyncIterator[AsyncSession]:
        async with factory() as session:
            yield session

    async def _noop_put(key, body, ct):
        return None

    app = create_app()
    app.dependency_overrides[get_session] = _session_override
    app.dependency_overrides[require_user] = lambda: user
    app.dependency_overrides[get_orchestrator] = lambda: _ScriptedOrchestrator()
    app.dependency_overrides[get_tiebreaker] = lambda: _NoopTiebreaker()
    app.dependency_overrides[get_put_artifact] = lambda: _noop_put
    return app


async def test_e2e_md_residential_offer_flow(db_engine):
    user = ClerkUser(clerk_user_id="user_1", email="agent@example.com")
    app = _app(db_engine, user)

    mls = (FIXTURES / "mls_sample.txt").read_bytes()
    pre = (FIXTURES / "preapproval_sample.txt").read_bytes()

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        deal_id = (await client.post("/deals", json={})).json()["id"]

        resp = await client.post(
            f"/deals/{deal_id}/artifacts",
            files=[
                ("artifacts", ("mls.txt", mls, "text/plain")),
                ("artifacts", ("preapp.txt", pre, "text/plain")),
            ],
        )
        assert resp.status_code == 200

        # Agent corrects the price
        patch = await client.patch(
            f"/deals/{deal_id}",
            json={"overrides": [{"path": "terms.price", "value": 645_000}]},
        )
        assert patch.status_code == 200

        final = (await client.get(f"/deals/{deal_id}")).json()["deal"]

    assert final["property"]["address"] == "123 Main Street"
    assert final["property"]["county"] == "Montgomery"
    assert final["property"]["year_built"] == 1972
    assert final["property"]["hoa_name"] == "Bethesda Greens HOA"
    assert final["terms"]["price"] == 645_000
    assert final["terms"]["financing_type"] == "conventional"
    assert final["terms"]["down_payment"] == 130_000
    assert final["parties"]["buyers"][0]["name"] == "Jane Doe"
    assert final["parties"]["listing_agent"]["name"] == "Sarah Klein"
    assert final["parties"]["lender"]["name"] == "Acme Mortgage"
    assert final["situation_flags"]["pre_1978"] is True
    assert final["situation_flags"]["gcaar_region"] is True
    assert final["situation_flags"]["hoa"] is True
    assert final["provenance"]["fields"]["terms.price"]["agent_override"] is True
    assert final["provenance"]["fields"]["terms.price"]["confidence"] == 1.0
    assert final["provenance"]["fields"]["property.address"]["source_doc_id"]
