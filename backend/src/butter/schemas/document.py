from pydantic import BaseModel

from butter.models.document import DocumentKind


class DocumentOut(BaseModel):
    id: str
    deal_id: str
    kind: DocumentKind
    original_filename: str
    content_type: str
    size_bytes: int

    model_config = {"from_attributes": True}
