import io
import zipfile
from collections.abc import AsyncIterator
from pathlib import Path

from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from butter.auth import ClerkUser, require_user
from butter.db import get_session
from butter.main import create_app
from butter.models import DealRow
from butter.routes.packets import get_form_store, get_rationale_generator
from butter.schemas.deal import Deal, Party, PartyRole, Property, Terms

FIXTURE_FORMS = Path(__file__).resolve().parent.parent / "fixtures" / "forms"


class _NoopRationale:
    async def generate(self, deal, sel):
        return []


def _app(engine, user: ClerkUser):
    factory = async_sessionmaker(engine, expire_on_commit=False)

    async def _session_override() -> AsyncIterator[AsyncSession]:
        async with factory() as session:
            yield session

    from butter.forms.store import FormTemplateStore

    app = create_app()
    app.dependency_overrides[get_session] = _session_override
    app.dependency_overrides[require_user] = lambda: user
    app.dependency_overrides[get_form_store] = lambda: FormTemplateStore(FIXTURE_FORMS)
    app.dependency_overrides[get_rationale_generator] = lambda: _NoopRationale()
    return app


async def _seed_deal(engine, owner_id: str) -> str:
    deal = Deal()
    deal.parties.buyers = [Party(role=PartyRole.BUYER, name="Jane Doe")]
    deal.property = Property(address="123 Main St", county="Montgomery", year_built=1972)
    deal.terms = Terms(price=650_000)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as session:
        row = DealRow(owner_user_id=owner_id, payload=deal.model_dump(mode="json"))
        session.add(row)
        await session.commit()
        await session.refresh(row)
        return row.id


async def test_packet_endpoint_returns_zip(db_engine):
    user = ClerkUser(clerk_user_id="user_1", email="agent@example.com")
    app = _app(db_engine, user)
    deal_id = await _seed_deal(db_engine, user.clerk_user_id)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.post(f"/deals/{deal_id}/packet")
        assert resp.status_code == 200
        assert resp.headers["content-type"] == "application/zip"

    archive = zipfile.ZipFile(io.BytesIO(resp.content))
    names = archive.namelist()
    assert "test_offer.pdf" in names
    assert "manifest.json" in names
    manifest = archive.read("manifest.json").decode("utf-8")
    assert "test_offer" in manifest


async def test_packet_returns_404_for_wrong_owner(db_engine):
    owner = ClerkUser(clerk_user_id="user_1", email="a@example.com")
    other = ClerkUser(clerk_user_id="user_2", email="b@example.com")
    deal_id = await _seed_deal(db_engine, owner.clerk_user_id)
    app_other = _app(db_engine, other)
    transport = ASGITransport(app=app_other)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.post(f"/deals/{deal_id}/packet")
    assert resp.status_code == 404


async def test_filled_pdf_contains_deal_data(db_engine):
    from butter.forms.pdf_ops import read_acroform_fields

    user = ClerkUser(clerk_user_id="user_1", email="agent@example.com")
    app = _app(db_engine, user)
    deal_id = await _seed_deal(db_engine, user.clerk_user_id)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.post(f"/deals/{deal_id}/packet")
        assert resp.status_code == 200

    archive = zipfile.ZipFile(io.BytesIO(resp.content))
    pdf_bytes = archive.read("test_offer.pdf")
    fields = {f.name: f.value for f in read_acroform_fields(pdf_bytes)}
    assert fields["buyer_name"] == "Jane Doe"
    assert fields["property_address"] == "123 Main St"
    assert fields["purchase_price"] == "$650,000"
