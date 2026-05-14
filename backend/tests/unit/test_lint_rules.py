from butter.forms.schemas import FieldMap, FormMetadata, FormTemplate, SelectionRule
from butter.schemas.deal import Deal
from butter.tools.lint_rules import LintFinding, lint


def _tmpl(form_id: str, *, required_when=None):
    return FormTemplate(
        metadata=FormMetadata(form_id=form_id, name=form_id),
        selection=SelectionRule(required_when=required_when),
        field_map=FieldMap(),
        blank_pdf_path="x",
    )


def test_dead_rule_flagged_when_no_deal_triggers_it():
    templates = [_tmpl("never", required_when="situation_flags.never_fires == True")]
    deals = [Deal()]
    findings = lint(templates, deals)
    assert any(
        isinstance(f, LintFinding) and f.kind == "dead_rule" and f.form_id == "never"
        for f in findings
    )


def test_rule_with_invalid_expression_flagged():
    templates = [_tmpl("broken", required_when="not parseable <<")]
    deals = [Deal()]
    findings = lint(templates, deals)
    assert any(f.kind == "invalid_expression" and f.form_id == "broken" for f in findings)


def test_unused_situation_flag_flagged():
    templates = [_tmpl("any", required_when="True")]
    deal = Deal()
    deal.situation_flags = {"orphan_flag": True}
    findings = lint(templates, [deal])
    assert any(f.kind == "unused_flag" and "orphan_flag" in f.message for f in findings)


def test_no_findings_when_everything_clean():
    templates = [_tmpl("real", required_when="situation_flags.hoa == True")]
    deal = Deal()
    deal.situation_flags = {"hoa": True}
    findings = lint(templates, [deal])
    assert findings == []
