from pathlib import Path

from butter.forms.filler import fill
from butter.forms.pdf_ops import read_acroform_fields
from butter.forms.schemas import (
    FieldEntry,
    FieldMap,
    FormMetadata,
    FormTemplate,
    SelectionRule,
)
from butter.schemas.deal import Deal, Party, PartyRole, Property, Terms

BLANK = (
    Path(__file__).resolve().parent.parent
    / "fixtures"
    / "forms"
    / "test_offer"
    / "blank.pdf"
)


def _deal():
    d = Deal()
    d.parties.buyers = [Party(role=PartyRole.BUYER, name="Jane Doe")]
    d.property = Property(address="123 Main St", county="Montgomery", year_built=1972)
    d.terms = Terms(price=650_000)
    return d


def _template() -> FormTemplate:
    return FormTemplate(
        metadata=FormMetadata(form_id="test_offer", name="Test Offer"),
        selection=SelectionRule(required_when="True"),
        field_map=FieldMap(
            fields=[
                FieldEntry(pdf_field="buyer_name", deal_path="parties.buyers[0].name"),
                FieldEntry(pdf_field="property_address", deal_path="property.address"),
                FieldEntry(
                    pdf_field="purchase_price",
                    deal_path="terms.price",
                    transform="currency_usd",
                ),
                FieldEntry(pdf_field="year_built", deal_path="property.year_built"),
                FieldEntry(pdf_field="county", deal_path="property.county"),
            ]
        ),
        blank_pdf_path=str(BLANK),
    )


def test_fill_writes_all_mapped_fields():
    out = fill(_template(), BLANK.read_bytes(), _deal())
    fields = {f.name: f.value for f in read_acroform_fields(out)}
    assert fields["buyer_name"] == "Jane Doe"
    assert fields["property_address"] == "123 Main St"
    assert fields["purchase_price"] == "$650,000"
    assert fields["year_built"] == "1972"
    assert fields["county"] == "Montgomery"


def test_fill_is_deterministic_field_contents():
    out1 = fill(_template(), BLANK.read_bytes(), _deal())
    out2 = fill(_template(), BLANK.read_bytes(), _deal())
    fields_1 = {f.name: f.value for f in read_acroform_fields(out1)}
    fields_2 = {f.name: f.value for f in read_acroform_fields(out2)}
    assert fields_1 == fields_2


def test_fill_with_missing_deal_data_leaves_blank():
    d = Deal()
    out = fill(_template(), BLANK.read_bytes(), d)
    fields = {f.name: f.value for f in read_acroform_fields(out)}
    assert fields["buyer_name"] in ("", None)
    assert fields["purchase_price"] in ("", None)
