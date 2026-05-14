import pytest

from butter.forms.transforms import TransformError, apply


def test_identity_passes_through():
    assert apply("identity", "hello") == "hello"
    assert apply("identity", 42) == "42"
    assert apply("identity", None) == ""


def test_currency_usd_formats_dollars():
    assert apply("currency_usd", 650000) == "$650,000"
    assert apply("currency_usd", 0) == "$0"
    assert apply("currency_usd", None) == ""


def test_currency_usd_with_cents_truncates():
    assert apply("currency_usd", 650_000.99) == "$650,000"


def test_date_mdy():
    from datetime import date
    assert apply("date_mdy", date(2026, 5, 14)) == "05/14/2026"
    assert apply("date_mdy", "2026-05-14") == "05/14/2026"
    assert apply("date_mdy", None) == ""


def test_integer_with_commas():
    assert apply("integer_with_commas", 1234567) == "1,234,567"
    assert apply("integer_with_commas", 0) == "0"
    assert apply("integer_with_commas", None) == ""


def test_uppercase_lowercase():
    assert apply("uppercase", "Hello") == "HELLO"
    assert apply("lowercase", "HELLO") == "hello"


def test_boolean_yes_no():
    assert apply("boolean_yes_no", True) == "Yes"
    assert apply("boolean_yes_no", False) == "No"
    assert apply("boolean_yes_no", None) == ""


def test_phone_us_formats():
    assert apply("phone_us", "3015550144") == "(301) 555-0144"
    assert apply("phone_us", "(301) 555-0144") == "(301) 555-0144"
    assert apply("phone_us", "301-555-0144") == "(301) 555-0144"
    assert apply("phone_us", None) == ""


def test_unknown_transform_raises():
    with pytest.raises(TransformError, match="unknown transform"):
        apply("nonexistent", "x")
