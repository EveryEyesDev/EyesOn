"""Bank movements imported from the statement (ADR-0009)."""

from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Date, DateTime, ForeignKey, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.costs.models import FixedCost
from app.database import Base, Money
from app.fic.models import Document, FicProforma
from app.proforma.models import Proforma


class BankImport(Base):
    """An uploaded file: who, when, how many new rows and how many already seen."""

    __tablename__ = "bank_imports"

    id: Mapped[int] = mapped_column(primary_key=True)
    filename: Mapped[str] = mapped_column(String(255))
    imported_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    imported_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    new_rows: Mapped[int] = mapped_column(default=0)
    duplicate_rows: Mapped[int] = mapped_column(default=0)


class BankMovement(Base):
    __tablename__ = "bank_movements"

    id: Mapped[int] = mapped_column(primary_key=True)
    import_id: Mapped[int] = mapped_column(ForeignKey("bank_imports.id", ondelete="CASCADE"))
    booking_date: Mapped[date] = mapped_column(Date, index=True)
    # Positive = incoming, negative = outgoing.
    amount: Mapped[Decimal] = mapped_column(Money)
    description: Mapped[str] = mapped_column(Text)
    # Movement fingerprint (date, amount, description, repetition): the same
    # movement in two uploaded files is not counted twice.
    fingerprint: Mapped[str] = mapped_column(String(64), unique=True)
    # Several payments can settle the same proforma in installments.
    proforma_id: Mapped[int | None] = mapped_column(
        ForeignKey("proformas.id", ondelete="SET NULL"), index=True
    )
    # Or an issued or received invoice, or a proforma made directly on FIC. A
    # movement pays a single thing.
    document_id: Mapped[int | None] = mapped_column(
        ForeignKey("documents.id", ondelete="SET NULL"), index=True
    )
    fic_proforma_id: Mapped[int | None] = mapped_column(
        ForeignKey("fic_proformas.id", ondelete="SET NULL"), index=True
    )
    # Or a fixed cost: the installment of a recurring one (cost_date is the
    # installment day) or a one-off (cost_date is its date).
    fixed_cost_id: Mapped[int | None] = mapped_column(
        ForeignKey("fixed_costs.id", ondelete="SET NULL"), index=True
    )
    cost_date: Mapped[date | None] = mapped_column(Date)
    # "automatico" or "manuale": how it was matched.
    match_method: Mapped[str | None] = mapped_column(String(20))

    proforma: Mapped[Proforma | None] = relationship(lazy="joined")
    document: Mapped[Document | None] = relationship(lazy="joined")
    fic_proforma: Mapped[FicProforma | None] = relationship(lazy="joined")
    fixed_cost: Mapped[FixedCost | None] = relationship(lazy="joined")

    @property
    def matched(self) -> bool:
        return (
            self.proforma_id is not None
            or self.document_id is not None
            or self.fic_proforma_id is not None
            or self.fixed_cost_id is not None
        )
