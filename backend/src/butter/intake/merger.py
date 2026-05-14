from typing import Any

from butter.intake.orchestrator import ExtractionResult
from butter.schemas.deal import (
    Deal,
    FieldProvenance,
    Party,
    Property,
    Provenance,
    Terms,
)

_LEAF_PATHS_PROPERTY = (
    "address",
    "county",
    "mls_id",
    "apn",
    "type",
    "year_built",
    "hoa_name",
    "condo_name",
)
_LEAF_PATHS_TERMS = (
    "price",
    "emd_amount",
    "emd_deadline",
    "close_date",
    "financing_type",
    "down_payment",
)
_GCAAR_COUNTIES = frozenset({"Montgomery", "Prince Georges", "DC", "Washington DC"})


def _emit_property_facts(result: ExtractionResult) -> list[tuple[str, Any]]:
    prop = result.facts.property
    if prop is None:
        return []
    out: list[tuple[str, Any]] = []
    for field in _LEAF_PATHS_PROPERTY:
        v = getattr(prop, field, None)
        if v is not None:
            out.append((f"property.{field}", v))
    return out


def _emit_terms_facts(result: ExtractionResult) -> list[tuple[str, Any]]:
    terms = result.facts.terms
    if terms is None:
        return []
    out: list[tuple[str, Any]] = []
    for field in _LEAF_PATHS_TERMS:
        v = getattr(terms, field, None)
        if v is not None:
            out.append((f"terms.{field}", v))
    for field in ("inspection_days", "financing_days", "appraisal_days", "home_sale_days"):
        v = getattr(terms.contingencies, field, None)
        if v is not None:
            out.append((f"terms.contingencies.{field}", v))
    return out


def _emit_party_facts(result: ExtractionResult) -> list[tuple[str, Any]]:
    """Emit buyers/sellers with index-based path keys.

    KNOWN LIMITATION (v0): the index in `parties.buyers[N]` is doc-relative.
    If buyers[0] conflicts and buyers[1] resolves, the resolved party is
    appended to deal.parties.buyers but lands at runtime index 0, not 1.
    Provenance keys still reflect the original doc-relative position. The
    UI is expected to treat deal.parties.buyers as an unordered set and
    consult provenance separately. Entity matching across docs is a v1+
    concern.
    """
    out: list[tuple[str, Any]] = []
    parties = result.facts.parties
    for idx, buyer in enumerate(parties.buyers):
        out.append((f"parties.buyers[{idx}]", buyer))
    for idx, seller in enumerate(parties.sellers):
        out.append((f"parties.sellers[{idx}]", seller))
    for role_attr in ("buyer_agent", "listing_agent", "lender"):
        p = getattr(parties, role_attr)
        if p is not None:
            out.append((f"parties.{role_attr}", p))
    return out


def _resolve(
    observations: list[tuple[Any, str, float]],
) -> tuple[Any, str, float, list[dict]]:
    """observations: list of (value, doc_id, confidence). Returns
    (winning_value_or_None, winning_doc_id_or_'', winning_confidence,
    conflicts_list)."""
    if not observations:
        return None, "", 0.0, []

    if len({_key(v) for v, _, _ in observations}) == 1:
        # All sources agree — pick highest-confidence source.
        best = max(observations, key=lambda o: o[2])
        return best[0], best[1], best[2], []

    conflicts = [
        {"source_doc_id": doc, "value": _to_jsonish(v), "confidence": conf}
        for v, doc, conf in observations
    ]
    return None, "", 0.0, conflicts


def _key(v: Any) -> str:
    if isinstance(v, Party):
        return f"party:{v.role}:{v.name}:{v.email or ''}:{v.phone or ''}"
    return repr(v)


def _to_jsonish(v: Any) -> Any:
    if isinstance(v, Party):
        return v.model_dump(mode="json")
    return v


def merge_partials(results: list[ExtractionResult]) -> Deal:
    buckets: dict[str, list[tuple[Any, str, float]]] = {}

    def add(path: str, value: Any, doc_id: str, confidence: float) -> None:
        buckets.setdefault(path, []).append((value, doc_id, confidence))

    for r in results:
        confs = r.facts.confidences
        for path, value in _emit_property_facts(r) + _emit_terms_facts(r):
            add(path, value, r.doc_id, confs.get(path, 0.5))
        for path, party in _emit_party_facts(r):
            add(path, party, r.doc_id, confs.get(path + ".name", 0.5))
        for flag, value in r.facts.situation_flags.items():
            add(f"situation_flags.{flag}", value, r.doc_id, confs.get(f"situation_flags.{flag}", 0.5))

    deal = Deal()
    prov_fields: dict[str, FieldProvenance] = {}

    for path, observations in buckets.items():
        value, doc_id, conf, conflicts = _resolve(observations)
        prov_fields[path] = FieldProvenance(
            source_doc_id=doc_id or None,
            extracted_value=_to_jsonish(value) if value is not None else None,
            confidence=conf,
            conflicts=conflicts,
        )
        if value is None:
            continue
        _assign(deal, path, value)

    _derive_flags(deal)
    deal.provenance = Provenance(fields=prov_fields)
    return deal


def _assign(deal: Deal, path: str, value: Any) -> None:
    if path.startswith("property."):
        deal.property = deal.property or Property()
        setattr(deal.property, path.split(".", 1)[1], value)
    elif path.startswith("terms.contingencies."):
        deal.terms = deal.terms or Terms()
        setattr(deal.terms.contingencies, path.rsplit(".", 1)[1], value)
    elif path.startswith("terms."):
        deal.terms = deal.terms or Terms()
        setattr(deal.terms, path.split(".", 1)[1], value)
    elif path.startswith("parties.buyers["):
        if isinstance(value, Party):
            deal.parties.buyers.append(value)
    elif path.startswith("parties.sellers["):
        if isinstance(value, Party):
            deal.parties.sellers.append(value)
    elif path.startswith("parties."):
        attr = path.split(".", 1)[1]
        setattr(deal.parties, attr, value)
    elif path.startswith("situation_flags."):
        flag = path.split(".", 1)[1]
        deal.situation_flags[flag] = bool(value)


def _derive_flags(deal: Deal) -> None:
    if (
        deal.property
        and deal.property.year_built is not None
        and deal.property.year_built < 1978
    ):
        deal.situation_flags.setdefault("pre_1978", True)
    if deal.property and deal.property.county in _GCAAR_COUNTIES:
        deal.situation_flags.setdefault("gcaar_region", True)
