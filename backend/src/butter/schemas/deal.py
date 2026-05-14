from datetime import date
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field


class PartyRole(StrEnum):
    BUYER = "buyer"
    SELLER = "seller"
    BUYER_AGENT = "buyer_agent"
    LISTING_AGENT = "listing_agent"
    LENDER = "lender"


class Party(BaseModel):
    role: PartyRole
    name: str
    email: str | None = None
    phone: str | None = None
    company: str | None = None


class Property(BaseModel):
    address: str | None = None
    county: str | None = None
    mls_id: str | None = None
    apn: str | None = None
    type: str | None = None  # SFR, condo, townhome
    year_built: int | None = None
    hoa_name: str | None = None
    condo_name: str | None = None


class Contingencies(BaseModel):
    inspection_days: int | None = None
    financing_days: int | None = None
    appraisal_days: int | None = None
    home_sale_days: int | None = None


class Terms(BaseModel):
    price: int | None = None
    emd_amount: int | None = None
    emd_deadline: date | None = None
    close_date: date | None = None
    financing_type: str | None = None  # cash, conventional, fha, va
    down_payment: int | None = None
    contingencies: Contingencies = Field(default_factory=Contingencies)
    inclusions: list[str] = Field(default_factory=list)
    exclusions: list[str] = Field(default_factory=list)


class FieldProvenance(BaseModel):
    source_doc_id: str | None = None
    extracted_value: Any = None
    confidence: float = 0.0
    agent_override: bool = False
    conflicts: list[dict[str, Any]] = Field(default_factory=list)


class Provenance(BaseModel):
    fields: dict[str, FieldProvenance] = Field(default_factory=dict)


class Deal(BaseModel):
    class Parties(BaseModel):
        buyers: list[Party] = Field(default_factory=list)
        sellers: list[Party] = Field(default_factory=list)
        buyer_agent: Party | None = None
        listing_agent: Party | None = None
        lender: Party | None = None

    parties: Parties = Field(default_factory=Parties)
    property: Property | None = None
    terms: Terms | None = None
    situation_flags: dict[str, bool] = Field(default_factory=dict)
    provenance: Provenance = Field(default_factory=Provenance)


class DealFacts(BaseModel):
    """A partial extraction from one source document. All fields optional."""

    parties: Deal.Parties = Field(default_factory=Deal.Parties)
    property: Property | None = None
    terms: Terms | None = None
    situation_flags: dict[str, bool] = Field(default_factory=dict)
    confidences: dict[str, float] = Field(default_factory=dict)
