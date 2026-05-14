import pytest

from butter.auth import ClerkUser, require_user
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


async def test_create_and_get_deal(db_engine, monkeypatch):
    from httpx import ASGITransport, AsyncClient

    from butter.db import make_sessionmaker
    from butter.main import create_app
    from butter.routes import deals as deals_route

    factory = make_sessionmaker(db_engine)
    monkeypatch.setattr(deals_route, "session_factory", factory)

    app = create_app()
    app.dependency_overrides[require_user] = lambda: ClerkUser(
        clerk_user_id="user_1", email="agent@example.com"
    )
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
