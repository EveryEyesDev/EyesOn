"""E-signature requests for contracts (ADR-0010)."""

from datetime import datetime
from enum import StrEnum

from sqlalchemy import DateTime, ForeignKey, LargeBinary, String, func
from sqlalchemy.orm import Mapped, deferred, mapped_column

from app.database import Base, enum_column


class SignatureStatus(StrEnum):
    INVIATA = "inviata"  # waiting for the signature
    FIRMATA = "firmata"
    RIFIUTATA = "rifiutata"
    SCADUTA = "scaduta"
    ANNULLATA = "annullata"


class ContractSignature(Base):
    __tablename__ = "contract_signatures"

    id: Mapped[int] = mapped_column(primary_key=True)
    contract_id: Mapped[int] = mapped_column(
        ForeignKey("contracts.id", ondelete="CASCADE"), index=True
    )
    yousign_request_id: Mapped[str] = mapped_column(String(64), unique=True)
    status: Mapped[SignatureStatus] = mapped_column(
        enum_column(SignatureStatus, "signature_status"), default=SignatureStatus.INVIATA
    )
    signer_email: Mapped[str] = mapped_column(String(254))
    sent_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # The signed PDF, downloaded from YouSign once signed. deferred: it is read
    # from the database only when really needed (download), not on every list.
    signed_pdf: Mapped[bytes | None] = deferred(mapped_column(LargeBinary))
