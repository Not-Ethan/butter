from butter.forms.schemas import (
    FieldEntry,
    FieldMap,
    FormMetadata,
    FormTemplate,
    SelectionRule,
)


def test_form_metadata_minimal():
    m = FormMetadata(form_id="md_property_disclosure", name="MD Property Disclosure")
    assert m.form_id == "md_property_disclosure"
    assert m.source == "unknown"
    assert m.version == "1"
    assert m.jurisdiction == "MD"


def test_field_entry_with_transform_and_fallback():
    fe = FieldEntry(
        pdf_field="purchase_price",
        deal_path="terms.price",
        transform="currency_usd",
        required=True,
        fallback=None,
    )
    assert fe.required is True
    assert fe.transform == "currency_usd"


def test_field_map_holds_list_of_fields():
    fm = FieldMap(
        fields=[
            FieldEntry(pdf_field="a", deal_path="x.y"),
            FieldEntry(pdf_field="b", deal_path="x.z", transform="uppercase"),
        ]
    )
    assert len(fm.fields) == 2
    assert fm.fields[0].transform == "identity"  # default


def test_selection_rule_defaults():
    sr = SelectionRule(required_when="True")
    assert sr.required_when == "True"
    assert sr.recommended_when is None
    assert sr.conflicts_with == []
    assert sr.explanation == ""


def test_form_template_composes_pieces():
    tmpl = FormTemplate(
        metadata=FormMetadata(form_id="x", name="X"),
        selection=SelectionRule(required_when="True"),
        field_map=FieldMap(fields=[FieldEntry(pdf_field="f", deal_path="a.b")]),
        blank_pdf_path="forms/x/blank.pdf",
    )
    assert tmpl.metadata.form_id == "x"
    assert tmpl.field_map.fields[0].pdf_field == "f"
    assert tmpl.blank_pdf_path.endswith("blank.pdf")
