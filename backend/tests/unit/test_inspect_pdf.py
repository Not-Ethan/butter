from pathlib import Path

import yaml

from butter.tools.inspect_pdf import draft_field_map

FIXTURE = (
    Path(__file__).resolve().parent.parent
    / "fixtures"
    / "forms"
    / "test_offer"
    / "blank.pdf"
)


def test_draft_field_map_includes_all_fields_with_placeholders():
    yaml_text = draft_field_map(FIXTURE.read_bytes())
    parsed = yaml.safe_load(yaml_text)
    field_names = [f["pdf_field"] for f in parsed["fields"]]
    assert set(field_names) >= {
        "buyer_name", "property_address", "purchase_price", "year_built", "county"
    }


def test_draft_field_map_guesses_common_deal_paths():
    yaml_text = draft_field_map(FIXTURE.read_bytes())
    parsed = yaml.safe_load(yaml_text)
    by_pdf = {f["pdf_field"]: f for f in parsed["fields"]}
    assert by_pdf["buyer_name"]["deal_path"].startswith("parties.buyers")
    assert by_pdf["property_address"]["deal_path"] == "property.address"
    assert by_pdf["purchase_price"]["deal_path"] == "terms.price"
    assert by_pdf["purchase_price"].get("transform") == "currency_usd"
