"""CLI: lint a directory of form templates for dead rules and unused flags.

Usage:
    uv run python -m butter.tools.lint_rules <forms_dir> [<deals_json>]
"""
import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path

from butter.forms.expressions import ExpressionError, evaluate
from butter.forms.schemas import FormTemplate
from butter.forms.store import FormTemplateStore
from butter.schemas.deal import Deal


@dataclass(frozen=True)
class LintFinding:
    kind: str  # dead_rule | invalid_expression | unused_flag
    form_id: str
    message: str


_FLAG_REF = re.compile(r"situation_flags\.([A-Za-z_][A-Za-z_0-9]*)")


def lint(templates: list[FormTemplate], deals: list[Deal]) -> list[LintFinding]:
    findings: list[LintFinding] = []

    referenced_flags: set[str] = set()
    for t in templates:
        rule = t.selection
        for expr in (rule.required_when, rule.recommended_when):
            if expr:
                referenced_flags.update(_FLAG_REF.findall(expr))

    for t in templates:
        rule = t.selection
        if rule.required_when is None and rule.recommended_when is None:
            continue
        fired = False
        broken = False
        for expr in (rule.required_when, rule.recommended_when):
            if not expr:
                continue
            try:
                for d in deals:
                    if evaluate(expr, d.model_dump(mode="python")):
                        fired = True
                        break
            except ExpressionError as e:
                broken = True
                findings.append(
                    LintFinding(
                        kind="invalid_expression",
                        form_id=t.metadata.form_id,
                        message=f"{expr!r}: {e}",
                    )
                )
        if not fired and not broken:
            findings.append(
                LintFinding(
                    kind="dead_rule",
                    form_id=t.metadata.form_id,
                    message="no deal in the supplied corpus triggers this rule",
                )
            )

    used_flags: set[str] = set()
    for d in deals:
        used_flags.update(d.situation_flags.keys())
    for flag in used_flags - referenced_flags:
        findings.append(
            LintFinding(
                kind="unused_flag",
                form_id="",
                message=f"flag {flag!r} appears in test deals but no rule references it",
            )
        )

    return findings


def main() -> None:
    if len(sys.argv) < 2:
        print("usage: python -m butter.tools.lint_rules <forms_dir> [<deals_json>]", file=sys.stderr)
        sys.exit(2)
    forms_dir = Path(sys.argv[1])
    store = FormTemplateStore(forms_dir)
    templates = store.all()
    deals: list[Deal] = []
    if len(sys.argv) >= 3:
        for raw in json.loads(Path(sys.argv[2]).read_text()):
            deals.append(Deal.model_validate(raw))
    findings = lint(templates, deals)
    for f in findings:
        print(f"{f.kind}\t{f.form_id}\t{f.message}")
    sys.exit(1 if findings else 0)


if __name__ == "__main__":
    main()
