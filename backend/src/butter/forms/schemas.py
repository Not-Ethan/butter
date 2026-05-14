from pydantic import BaseModel, Field


class FormMetadata(BaseModel):
    form_id: str
    name: str
    source: str = "unknown"
    version: str = "1"
    jurisdiction: str = "MD"
    effective_from: str | None = None
    effective_to: str | None = None


class FieldEntry(BaseModel):
    pdf_field: str
    deal_path: str
    transform: str = "identity"
    required: bool = False
    fallback: str | None = None


class FieldMap(BaseModel):
    fields: list[FieldEntry] = Field(default_factory=list)


class SelectionRule(BaseModel):
    required_when: str | None = None
    recommended_when: str | None = None
    conflicts_with: list[str] = Field(default_factory=list)
    explanation: str = ""


class FormTemplate(BaseModel):
    metadata: FormMetadata
    selection: SelectionRule
    field_map: FieldMap
    blank_pdf_path: str
