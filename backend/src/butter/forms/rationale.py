from dataclasses import dataclass
from typing import Literal

from butter.forms.selection import SelectedForm, SelectionResult
from butter.llm.client import LLMClient
from butter.llm.prompts import FORM_RATIONALE_PROMPT
from butter.schemas.deal import Deal

_TOOL = {
    "name": "rationale",
    "description": "Produce a one-sentence plain-English reason this form is included.",
    "input_schema": {
        "type": "object",
        "properties": {"reason": {"type": "string"}},
        "required": ["reason"],
    },
}


@dataclass(frozen=True)
class RationaleEntry:
    form_id: str
    kind: Literal["required", "recommended"]
    reason: str


class RationaleGenerator:
    def __init__(self, llm: LLMClient) -> None:
        self._llm = llm

    async def generate(self, deal: Deal, sel: SelectionResult) -> list[RationaleEntry]:
        out: list[RationaleEntry] = []
        for f in sel.required:
            out.append(await self._one(deal, f, "required"))
        for f in sel.recommended:
            out.append(await self._one(deal, f, "recommended"))
        return out

    async def _one(
        self, deal: Deal, form: SelectedForm, kind: Literal["required", "recommended"]
    ) -> RationaleEntry:
        text = (
            f"Form: {form.form_id}\n"
            f"Rule explanation: {form.reason}\n"
            f"Deal facts: {deal.model_dump(mode='json')}\n"
        )
        call = await self._llm.call_with_tool(
            system=FORM_RATIONALE_PROMPT,
            user_content=[{"type": "text", "text": text}],
            tool=_TOOL,
            cache_system=True,
            max_tokens=200,
        )
        return RationaleEntry(form_id=form.form_id, kind=kind, reason=str(call.input.get("reason", "")))
