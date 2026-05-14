from butter.intake.merger import merge_partials
from butter.intake.orchestrator import ExtractionResult
from butter.models.document import DocumentKind
from butter.schemas.deal import (
    DealFacts,
    Party,
    PartyRole,
    Property,
    Terms,
)


def _facts(
    *,
    buyer: str | None = None,
    address: str | None = None,
    price: int | None = None,
    year_built: int | None = None,
    county: str | None = None,
    confidences: dict[str, float] | None = None,
) -> DealFacts:
    facts = DealFacts()
    if buyer is not None:
        facts.parties.buyers = [Party(role=PartyRole.BUYER, name=buyer)]
    if address is not None:
        facts.property = Property(address=address)
    if price is not None:
        facts.terms = Terms(price=price)
    if year_built is not None:
        prop = facts.property or Property()
        prop.year_built = year_built
        facts.property = prop
    if county is not None:
        prop = facts.property or Property()
        prop.county = county
        facts.property = prop
    facts.confidences = confidences or {}
    return facts


def test_merge_non_conflicting_partials():
    r1 = ExtractionResult(doc_id="doc_a", kind=DocumentKind.MLS_LISTING, facts=_facts(address="123 Main St"))
    r2 = ExtractionResult(doc_id="doc_b", kind=DocumentKind.PRE_APPROVAL, facts=_facts(buyer="Jane Doe", price=650_000))

    deal = merge_partials([r1, r2])

    assert deal.property.address == "123 Main St"
    assert deal.parties.buyers[0].name == "Jane Doe"
    assert deal.terms.price == 650_000
    assert deal.provenance.fields["property.address"].source_doc_id == "doc_a"
    assert deal.provenance.fields["terms.price"].source_doc_id == "doc_b"


def test_merge_conflict_surfaces_both_values():
    r1 = ExtractionResult(doc_id="doc_a", kind=DocumentKind.MLS_LISTING, facts=_facts(price=650_000))
    r2 = ExtractionResult(doc_id="doc_b", kind=DocumentKind.OFFER_EMAIL, facts=_facts(price=655_000))

    deal = merge_partials([r1, r2])

    prov = deal.provenance.fields["terms.price"]
    assert deal.terms is None or deal.terms.price is None  # unresolved
    assert len(prov.conflicts) == 2
    sources = {c["source_doc_id"]: c["value"] for c in prov.conflicts}
    assert sources == {"doc_a": 650_000, "doc_b": 655_000}


def test_year_built_under_1978_sets_pre_1978_flag():
    r1 = ExtractionResult(doc_id="doc_a", kind=DocumentKind.MLS_LISTING, facts=_facts(year_built=1972))
    deal = merge_partials([r1])
    assert deal.situation_flags["pre_1978"] is True


def test_higher_confidence_wins_when_equal_value_repeated():
    r1 = ExtractionResult(
        doc_id="doc_a",
        kind=DocumentKind.MLS_LISTING,
        facts=_facts(address="123 Main St", confidences={"property.address": 0.7}),
    )
    r2 = ExtractionResult(
        doc_id="doc_b",
        kind=DocumentKind.PRIOR_CONTRACT,
        facts=_facts(address="123 Main St", confidences={"property.address": 0.95}),
    )
    deal = merge_partials([r1, r2])
    assert deal.provenance.fields["property.address"].source_doc_id == "doc_b"
    assert deal.provenance.fields["property.address"].confidence == 0.95


def test_county_montgomery_sets_gcaar_region_flag():
    r1 = ExtractionResult(
        doc_id="doc_a",
        kind=DocumentKind.MLS_LISTING,
        facts=_facts(county="Montgomery"),
    )
    deal = merge_partials([r1])
    assert deal.situation_flags["gcaar_region"] is True


def test_empty_input_returns_empty_deal():
    deal = merge_partials([])
    assert deal.parties.buyers == []
    assert deal.property is None
    assert deal.terms is None
    assert deal.provenance.fields == {}
