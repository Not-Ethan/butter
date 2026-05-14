from butter.forms.field_evaluator import evaluate_field
from butter.forms.pdf_ops import fill_acroform_fields
from butter.forms.schemas import FormTemplate
from butter.schemas.deal import Deal


def fill(template: FormTemplate, blank_pdf_bytes: bytes, deal: Deal) -> bytes:
    """Apply the template's field map to the deal, fill the blank PDF."""
    values: dict[str, str] = {}
    for entry in template.field_map.fields:
        values[entry.pdf_field] = evaluate_field(entry, deal)
    return fill_acroform_fields(blank_pdf_bytes, values)
