from pathlib import Path

from butter.forms.pdf_ops import fill_acroform_fields, read_acroform_fields

FIXTURE = (
    Path(__file__).resolve().parent.parent
    / "fixtures"
    / "forms"
    / "test_offer"
    / "blank.pdf"
)


def test_read_acroform_fields_lists_expected_names():
    body = FIXTURE.read_bytes()
    names = {f.name for f in read_acroform_fields(body)}
    assert {"buyer_name", "property_address", "purchase_price", "year_built", "county"} <= names


def test_fill_acroform_fields_writes_values_and_roundtrips():
    body = FIXTURE.read_bytes()
    filled = fill_acroform_fields(
        body,
        {
            "buyer_name": "Jane Doe",
            "property_address": "123 Main St",
            "purchase_price": "$650,000",
            "year_built": "1972",
            "county": "Montgomery",
        },
    )
    assert filled != body
    fields_after = {f.name: f.value for f in read_acroform_fields(filled)}
    assert fields_after["buyer_name"] == "Jane Doe"
    assert fields_after["property_address"] == "123 Main St"
    assert fields_after["purchase_price"] == "$650,000"


def test_fill_with_unknown_field_is_silent_no_op():
    body = FIXTURE.read_bytes()
    filled = fill_acroform_fields(body, {"nonexistent_field": "x"})
    assert filled != b""
