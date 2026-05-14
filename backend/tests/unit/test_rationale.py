from butter.forms.rationale import RationaleEntry, RationaleGenerator
from butter.forms.selection import SelectedForm, SelectionResult
from butter.llm.client import ToolCall
from butter.schemas.deal import Deal


class _FakeLLM:
    def __init__(self, mapping: dict[str, str]):
        self._mapping = mapping
        self.calls = 0

    async def call_with_tool(self, **kwargs):
        self.calls += 1
        for block in kwargs["user_content"]:
            text = block.get("text", "")
            for form_id, reason in self._mapping.items():
                if form_id in text:
                    return ToolCall(name="rationale", input={"reason": reason})
        return ToolCall(name="rationale", input={"reason": "unknown"})


async def test_rationale_generated_per_required_form():
    sel = SelectionResult(
        required=[
            SelectedForm(form_id="lead_paint", reason="federal — pre-1978"),
            SelectedForm(form_id="md_disclosure", reason="MD statutory"),
        ],
        recommended=[],
    )
    llm = _FakeLLM(
        {
            "lead_paint": "Federal lead-paint disclosure required because the property was built in 1972.",
            "md_disclosure": "Maryland law requires sellers to provide a residential property disclosure.",
        }
    )
    gen = RationaleGenerator(llm=llm)
    entries = await gen.generate(Deal(), sel)
    by_id = {e.form_id: e for e in entries}
    assert by_id["lead_paint"].reason.startswith("Federal lead-paint")
    assert by_id["md_disclosure"].reason.startswith("Maryland law")
    assert llm.calls == 2


async def test_rationale_includes_recommended_too():
    sel = SelectionResult(
        required=[],
        recommended=[SelectedForm(form_id="hoa_addendum", reason="HOA flag set")],
    )
    llm = _FakeLLM({"hoa_addendum": "HOA detected; addendum recommended."})
    gen = RationaleGenerator(llm=llm)
    entries = await gen.generate(Deal(), sel)
    assert entries[0].form_id == "hoa_addendum"
    assert entries[0].kind == "recommended"


async def test_empty_selection_returns_empty():
    gen = RationaleGenerator(llm=_FakeLLM({}))
    entries = await gen.generate(Deal(), SelectionResult())
    assert entries == []
