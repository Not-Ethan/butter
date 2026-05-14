from enum import StrEnum

from sqlalchemy import BigInteger, Enum, String
from sqlalchemy.orm import Mapped, mapped_column

from butter.models.base import Base


class DocumentKind(StrEnum):
    UNKNOWN = "unknown"
    MLS_LISTING = "mls_listing"
    PRE_APPROVAL = "pre_approval"
    BUSINESS_CARD = "business_card"
    OFFER_EMAIL = "offer_email"
    ID_DOCUMENT = "id_document"
    PRIOR_CONTRACT = "prior_contract"
    OTHER = "other"


class Document(Base):
    __tablename__ = "documents"

    deal_id: Mapped[str] = mapped_column(String(64), index=True)
    owner_user_id: Mapped[str] = mapped_column(String(64), index=True)
    kind: Mapped[DocumentKind] = mapped_column(
        Enum(
            DocumentKind,
            values_callable=lambda e: [m.value for m in e],
            native_enum=False,
            length=32,
        ),
        default=DocumentKind.UNKNOWN,
    )
    storage_key: Mapped[str] = mapped_column(String(512))
    original_filename: Mapped[str] = mapped_column(String(255))
    content_type: Mapped[str] = mapped_column(String(128))
    size_bytes: Mapped[int] = mapped_column(BigInteger)
