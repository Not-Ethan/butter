from typing import Any

from butter.forms.expressions import evaluate as eval_expr
from butter.forms.schemas import FieldEntry
from butter.forms.transforms import apply as apply_transform
from butter.schemas.deal import Deal


def evaluate_field(entry: FieldEntry, deal: Deal) -> str:
    raw = _resolve_path(entry.deal_path, deal)
    if raw is None and entry.fallback is not None:
        raw = eval_expr(entry.fallback, _context_for(deal))
    return apply_transform(entry.transform, raw)


def _context_for(deal: Deal) -> dict[str, Any]:
    """Flatten a Deal into a dict-of-dicts so the expression evaluator can
    use attribute-style access seamlessly."""
    return deal.model_dump(mode="python")


def _resolve_path(path: str, deal: Deal) -> Any:
    """Resolve a dotted path with optional [N] indices against `deal`."""
    current: Any = _context_for(deal)
    for segment in _split_path(path):
        if current is None:
            return None
        attr, indices = segment
        if isinstance(current, dict):
            current = current.get(attr)
        else:
            current = getattr(current, attr, None)
        for idx in indices:
            if current is None:
                return None
            try:
                current = current[idx]
            except (IndexError, KeyError, TypeError):
                return None
    return current


def _split_path(path: str) -> list[tuple[str, list[int]]]:
    """Split `parties.buyers[0].name` into [("parties", []), ("buyers", [0]), ("name", [])]."""
    out: list[tuple[str, list[int]]] = []
    for segment in path.split("."):
        attr = segment
        indices: list[int] = []
        while "[" in attr and attr.endswith("]"):
            open_idx = attr.index("[")
            indices.insert(0, int(attr[open_idx + 1 : -1]))
            attr = attr[:open_idx]
        out.append((attr, indices))
    return out
