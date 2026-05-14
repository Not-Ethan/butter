from butter.forms.schemas import (
    FieldMap,
    FormMetadata,
    FormTemplate,
    SelectionRule,
)
from butter.forms.selection import SelectionEngine
from butter.schemas.deal import Deal, Property


def _tmpl(form_id: str, *, required_when=None, recommended_when=None, conflicts_with=None, explanation=""):
    return FormTemplate(
        metadata=FormMetadata(form_id=form_id, name=form_id),
        selection=SelectionRule(
            required_when=required_when,
            recommended_when=recommended_when,
            conflicts_with=conflicts_with or [],
            explanation=explanation,
        ),
        field_map=FieldMap(),
        blank_pdf_path="forms/" + form_id + "/blank.pdf",
    )


def test_required_when_true_includes_form():
    eng = SelectionEngine([_tmpl("always", required_when="True")])
    result = eng.select(Deal())
    assert "always" in [f.form_id for f in result.required]


def test_required_when_false_excludes_form():
    eng = SelectionEngine([_tmpl("never", required_when="False")])
    result = eng.select(Deal())
    assert result.required == []


def test_pre_1978_required_for_old_property():
    deal = Deal()
    deal.property = Property(year_built=1972)
    deal.situation_flags = {"pre_1978": True}
    eng = SelectionEngine(
        [_tmpl("lead_paint", required_when="situation_flags.pre_1978 == True")]
    )
    result = eng.select(deal)
    assert [f.form_id for f in result.required] == ["lead_paint"]


def test_recommended_when_distinct_from_required():
    eng = SelectionEngine(
        [_tmpl("rec", recommended_when="True")]
    )
    result = eng.select(Deal())
    assert result.required == []
    assert [f.form_id for f in result.recommended] == ["rec"]


def test_conflicts_with_drops_alternates():
    mar = _tmpl("mar_contract", required_when="True", conflicts_with=["gcaar_contract"])
    gcaar = _tmpl(
        "gcaar_contract",
        required_when="situation_flags.gcaar_region == True",
        conflicts_with=["mar_contract"],
    )
    eng = SelectionEngine([mar, gcaar])

    deal_md = Deal()
    deal_md.situation_flags = {}
    res_md = eng.select(deal_md)
    assert [f.form_id for f in res_md.required] == ["mar_contract"]

    deal_gcaar = Deal()
    deal_gcaar.situation_flags = {"gcaar_region": True}
    res_gcaar = eng.select(deal_gcaar)
    # Both match; gcaar's conflicts_with should drop mar (or vice versa).
    # Since both have equal-length conflicts_with, first-encountered wins.
    # We choose: gcaar takes precedence (more-specific rule wins). This is
    # achieved by ordering: gcaar's conflicts_with declaration removes mar.
    ids = [f.form_id for f in res_gcaar.required]
    # Exactly ONE of the two contract forms is present (no duplicates).
    contracts_present = [i for i in ids if i in ("mar_contract", "gcaar_contract")]
    assert len(contracts_present) == 1


def test_required_overrides_recommended_for_same_form():
    """If both rules match, the form is required (not duplicated as recommended)."""
    eng = SelectionEngine(
        [_tmpl("both", required_when="True", recommended_when="True")]
    )
    result = eng.select(Deal())
    assert [f.form_id for f in result.required] == ["both"]
    assert result.recommended == []


def test_explanation_carries_through():
    eng = SelectionEngine([_tmpl("x", required_when="True", explanation="always needed")])
    result = eng.select(Deal())
    assert result.required[0].reason == "always needed"
