from pathlib import Path

import pytest

from butter.forms.store import FormNotFoundError, FormTemplateStore

FIXTURE_DIR = Path(__file__).resolve().parent.parent / "fixtures" / "forms"


def test_store_loads_template_by_id():
    store = FormTemplateStore(FIXTURE_DIR)
    tmpl = store.get("test_offer")
    assert tmpl.metadata.form_id == "test_offer"
    assert tmpl.selection.required_when == "True"
    assert tmpl.field_map.fields[2].transform == "currency_usd"


def test_store_lists_all_templates():
    store = FormTemplateStore(FIXTURE_DIR)
    ids = sorted(t.metadata.form_id for t in store.all())
    assert "test_offer" in ids


def test_store_reads_blank_pdf_bytes():
    store = FormTemplateStore(FIXTURE_DIR)
    body = store.blank_pdf_bytes("test_offer")
    assert body.startswith(b"%PDF")


def test_store_missing_template_raises():
    store = FormTemplateStore(FIXTURE_DIR)
    with pytest.raises(FormNotFoundError):
        store.get("nope")
