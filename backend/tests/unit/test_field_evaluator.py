from butter.forms.field_evaluator import evaluate_field
from butter.forms.schemas import FieldEntry
from butter.schemas.deal import Deal, Party, PartyRole, Property, Terms


def _deal():
    deal = Deal()
    deal.parties.buyers = [Party(role=PartyRole.BUYER, name="Jane Doe", email="jane@x.com")]
    deal.property = Property(address="123 Main St", county="Montgomery", year_built=1972)
    deal.terms = Terms(price=650_000, financing_type="conventional")
    return deal


def test_evaluate_simple_path():
    fe = FieldEntry(pdf_field="addr", deal_path="property.address")
    assert evaluate_field(fe, _deal()) == "123 Main St"


def test_evaluate_with_transform():
    fe = FieldEntry(pdf_field="price", deal_path="terms.price", transform="currency_usd")
    assert evaluate_field(fe, _deal()) == "$650,000"


def test_evaluate_indexed_path():
    fe = FieldEntry(pdf_field="buyer", deal_path="parties.buyers[0].name")
    assert evaluate_field(fe, _deal()) == "Jane Doe"


def test_missing_path_returns_empty_string():
    fe = FieldEntry(pdf_field="x", deal_path="terms.emd_amount")
    assert evaluate_field(fe, _deal()) == ""


def test_missing_with_fallback_expression():
    fe = FieldEntry(
        pdf_field="x",
        deal_path="terms.emd_amount",
        fallback="terms.price",
        transform="currency_usd",
    )
    assert evaluate_field(fe, _deal()) == "$650,000"


def test_uppercase_transform_on_string():
    fe = FieldEntry(pdf_field="county", deal_path="property.county", transform="uppercase")
    assert evaluate_field(fe, _deal()) == "MONTGOMERY"


def test_missing_with_no_fallback_no_transform():
    fe = FieldEntry(pdf_field="x", deal_path="property.apn")
    assert evaluate_field(fe, _deal()) == ""
