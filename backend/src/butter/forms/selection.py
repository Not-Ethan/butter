from dataclasses import dataclass, field

from butter.forms.expressions import evaluate as eval_expr
from butter.forms.schemas import FormTemplate
from butter.schemas.deal import Deal


@dataclass(frozen=True)
class SelectedForm:
    form_id: str
    reason: str


@dataclass(frozen=True)
class SelectionResult:
    required: list[SelectedForm] = field(default_factory=list)
    recommended: list[SelectedForm] = field(default_factory=list)


class SelectionEngine:
    def __init__(self, templates: list[FormTemplate]) -> None:
        self._templates = templates

    def select(self, deal: Deal) -> SelectionResult:
        ctx = deal.model_dump(mode="python")
        required: list[SelectedForm] = []
        recommended: list[SelectedForm] = []

        for tmpl in self._templates:
            rule = tmpl.selection
            is_required = bool(rule.required_when and eval_expr(rule.required_when, ctx))
            is_recommended = bool(
                not is_required
                and rule.recommended_when
                and eval_expr(rule.recommended_when, ctx)
            )
            if is_required:
                required.append(SelectedForm(form_id=tmpl.metadata.form_id, reason=rule.explanation))
            elif is_recommended:
                recommended.append(SelectedForm(form_id=tmpl.metadata.form_id, reason=rule.explanation))

        included_ids = {f.form_id for f in required + recommended}

        # Apply conflicts_with: more-specific (longer conflicts list) wins.
        for tmpl in self._templates:
            if tmpl.metadata.form_id not in included_ids:
                continue
            for other in self._templates:
                if other.metadata.form_id == tmpl.metadata.form_id:
                    continue
                if other.metadata.form_id not in included_ids:
                    continue
                if other.metadata.form_id not in tmpl.selection.conflicts_with:
                    continue
                if len(tmpl.selection.conflicts_with) >= len(other.selection.conflicts_with):
                    required = [f for f in required if f.form_id != other.metadata.form_id]
                    recommended = [f for f in recommended if f.form_id != other.metadata.form_id]
                    included_ids.discard(other.metadata.form_id)

        return SelectionResult(required=required, recommended=recommended)
