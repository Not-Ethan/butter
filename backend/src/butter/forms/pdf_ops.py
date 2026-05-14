import io
from dataclasses import dataclass

from pypdf import PdfReader, PdfWriter


@dataclass(frozen=True)
class FieldInfo:
    name: str
    value: str | None = None
    field_type: str | None = None


def read_acroform_fields(pdf_bytes: bytes) -> list[FieldInfo]:
    reader = PdfReader(io.BytesIO(pdf_bytes))
    raw = reader.get_fields() or {}
    out: list[FieldInfo] = []
    for name, meta in raw.items():
        out.append(
            FieldInfo(
                name=name,
                value=meta.get("/V") if isinstance(meta, dict) else getattr(meta, "value", None),
                field_type=meta.get("/FT") if isinstance(meta, dict) else None,
            )
        )
    return out


def fill_acroform_fields(pdf_bytes: bytes, values: dict[str, str]) -> bytes:
    reader = PdfReader(io.BytesIO(pdf_bytes))
    writer = PdfWriter(clone_from=reader)

    available = set((reader.get_fields() or {}).keys())
    to_write = {k: v for k, v in values.items() if k in available}

    for page in writer.pages:
        writer.update_page_form_field_values(page, to_write)

    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()
