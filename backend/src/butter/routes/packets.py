import io
import json
import zipfile
from pathlib import Path
from typing import Protocol

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import Response
from sqlalchemy.ext.asyncio import AsyncSession

from butter.auth import ClerkUser, require_user
from butter.config import get_settings
from butter.db import get_session
from butter.forms.filler import fill
from butter.forms.rationale import RationaleGenerator
from butter.forms.selection import SelectionEngine
from butter.forms.store import FormTemplateStore
from butter.llm.client import LLMClient
from butter.models import DealRow
from butter.schemas.deal import Deal

router = APIRouter(prefix="/deals", tags=["packets"])


class _RationaleLike(Protocol):
    async def generate(self, deal: Deal, sel): ...


def get_form_store() -> FormTemplateStore:
    return FormTemplateStore(Path(get_settings().forms_dir))


def get_rationale_generator() -> _RationaleLike:
    s = get_settings()
    return RationaleGenerator(llm=LLMClient(api_key=s.anthropic_api_key, model=s.llm_model))


@router.post("/{deal_id}/packet")
async def generate_packet(
    deal_id: str,
    include_recommended: bool = True,
    user: ClerkUser = Depends(require_user),
    session: AsyncSession = Depends(get_session),
    store: FormTemplateStore = Depends(get_form_store),
    rationale: _RationaleLike = Depends(get_rationale_generator),
) -> Response:
    row = await session.get(DealRow, deal_id)
    if row is None or row.owner_user_id != user.clerk_user_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND)

    deal = Deal.model_validate(row.payload)
    templates = store.all()
    engine = SelectionEngine(templates)
    result = engine.select(deal)

    selected_ids: list[str] = [f.form_id for f in result.required]
    if include_recommended:
        selected_ids += [f.form_id for f in result.recommended]

    rationale_entries = await rationale.generate(deal, result)

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        for form_id in selected_ids:
            tmpl = store.get(form_id)
            blank = store.blank_pdf_bytes(form_id)
            filled = fill(tmpl, blank, deal)
            zf.writestr(f"{form_id}.pdf", filled)
        manifest = {
            "deal_id": deal_id,
            "required": [
                {"form_id": f.form_id, "rule_explanation": f.reason} for f in result.required
            ],
            "recommended": [
                {"form_id": f.form_id, "rule_explanation": f.reason} for f in result.recommended
            ],
            "rationale": [
                {"form_id": r.form_id, "kind": r.kind, "reason": r.reason}
                for r in rationale_entries
            ],
            "included": selected_ids,
        }
        zf.writestr("manifest.json", json.dumps(manifest, indent=2))

    return Response(
        content=buffer.getvalue(),
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="deal-{deal_id}.zip"'},
    )
