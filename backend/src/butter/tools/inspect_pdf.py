"""CLI: inspect a blank acroform PDF and emit a draft field_map.yaml.

Usage:
    uv run python -m butter.tools.inspect_pdf path/to/blank.pdf > field_map.yaml
"""
import sys
from pathlib import Path

import yaml

from butter.forms.pdf_ops import read_acroform_fields

# Heuristics for guessing deal paths from PDF field names. The form-ops
# engineer corrects these after the draft is emitted.
_GUESSES: list[tuple[tuple[str, ...], str, str | None]] = [
    (("buyer", "name"), "parties.buyers[0].name", None),
    (("buyer", "email"), "parties.buyers[0].email", None),
    (("buyer", "phone"), "parties.buyers[0].phone", "phone_us"),
    (("seller", "name"), "parties.sellers[0].name", None),
    (("listing", "agent"), "parties.listing_agent.name", None),
    (("buyer", "agent"), "parties.buyer_agent.name", None),
    (("lender",), "parties.lender.name", None),
    (("property", "address"), "property.address", None),
    (("address",), "property.address", None),
    (("county",), "property.county", None),
    (("mls",), "property.mls_id", None),
    (("apn",), "property.apn", None),
    (("year", "built"), "property.year_built", None),
    (("purchase", "price"), "terms.price", "currency_usd"),
    (("price",), "terms.price", "currency_usd"),
    (("emd",), "terms.emd_amount", "currency_usd"),
    (("close", "date"), "terms.close_date", "date_mdy"),
    (("financing",), "terms.financing_type", None),
    (("down", "payment"), "terms.down_payment", "currency_usd"),
]


def _guess(pdf_field: str) -> tuple[str, str | None]:
    name = pdf_field.lower()
    for tokens, deal_path, transform in _GUESSES:
        if all(t in name for t in tokens):
            return deal_path, transform
    return f"TODO.{pdf_field}", None


def draft_field_map(pdf_bytes: bytes) -> str:
    fields = read_acroform_fields(pdf_bytes)
    entries = []
    for fi in fields:
        field_name = str(fi.name)
        deal_path, transform = _guess(field_name)
        entry: dict[str, object] = {"pdf_field": field_name, "deal_path": deal_path}
        if transform:
            entry["transform"] = transform
        entries.append(entry)
    return yaml.safe_dump({"fields": entries}, sort_keys=False)


def main() -> None:
    if len(sys.argv) != 2:
        print("usage: python -m butter.tools.inspect_pdf <blank.pdf>", file=sys.stderr)
        sys.exit(2)
    body = Path(sys.argv[1]).read_bytes()
    sys.stdout.write(draft_field_map(body))


if __name__ == "__main__":
    main()
