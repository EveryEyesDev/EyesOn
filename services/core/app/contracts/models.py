"""Shopping centers, position contracts and contract templates (ADR-0024).

The structure follows the forecasting spreadsheet: for each shopping center,
one row per position with operator, weeks and weekly purchase price (what the
company pays the center) and sale price (what the operator pays the company),
with a different price in the Christmas period.
"""

from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum

from sqlalchemy import Date, DateTime, ForeignKey, Numeric, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base, Money, enum_column
from app.fic.models import Counterparty


class ContractKind(StrEnum):
    # Spreadsheet: "F" = fixed (all year), "S" = spot or Christmas hut.
    FISSO = "fisso"
    SPOT = "spot"
    MERCATINO = "mercatino"


class ContractStatus(StrEnum):
    BOZZA = "bozza"
    DA_FIRMARE = "da_firmare"
    FIRMATO = "firmato"
    ANNULLATO = "annullato"


class Pricing(StrEnum):
    # Price per week (multiplied by the weeks) or a lump sum for the whole
    # period (the Christmas huts in the spreadsheet: "2200 + 300" for 7 weeks).
    SETTIMANALE = "settimanale"
    A_CORPO = "a_corpo"


class ShoppingCenter(Base):
    __tablename__ = "shopping_centers"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120), unique=True)
    city: Mapped[str | None] = mapped_column(String(120))
    # Words that identify the center in invoice descriptions, separated by "|"
    # (e.g. "ametista|bologna"). They attribute invoice lines to the center
    # (ADR-0007).
    keywords: Mapped[str] = mapped_column(Text, default="")
    # The supplier that invoices the company for this center (owner or
    # manager).
    supplier_id: Mapped[int | None] = mapped_column(
        ForeignKey("counterparties.id", ondelete="SET NULL")
    )
    is_active: Mapped[bool] = mapped_column(default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    supplier: Mapped[Counterparty | None] = relationship(lazy="joined")


class ContractTemplate(Base):
    """The contract text, with placeholders like [Operatore] (see pdf.py)."""

    __tablename__ = "contract_templates"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120), unique=True)
    body: Mapped[str] = mapped_column(Text)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class Contract(Base):
    __tablename__ = "contracts"

    id: Mapped[int] = mapped_column(primary_key=True)
    shopping_center_id: Mapped[int] = mapped_column(
        ForeignKey("shopping_centers.id", ondelete="RESTRICT"), index=True
    )
    operator_name: Mapped[str] = mapped_column(String(255))
    # Email of whoever signs the contract for the operator (e-signature,
    # ADR-0010).
    operator_email: Mapped[str | None] = mapped_column(String(254))
    # The customer on Fatture in Cloud, once it has been imported.
    client_id: Mapped[int | None] = mapped_column(
        ForeignKey("counterparties.id", ondelete="SET NULL")
    )
    kind: Mapped[ContractKind] = mapped_column(enum_column(ContractKind, "contract_kind"))
    status: Mapped[ContractStatus] = mapped_column(
        enum_column(ContractStatus, "contract_status"), default=ContractStatus.BOZZA
    )
    # Description of the position in the center (e.g. "island in front of the
    # supermarket").
    location: Mapped[str | None] = mapped_column(String(255))
    start_date: Mapped[date] = mapped_column(Date, index=True)
    end_date: Mapped[date] = mapped_column(Date, index=True)
    template_id: Mapped[int | None] = mapped_column(
        ForeignKey("contract_templates.id", ondelete="SET NULL")
    )
    notes: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    shopping_center: Mapped[ShoppingCenter] = relationship(lazy="joined")
    client: Mapped[Counterparty | None] = relationship(lazy="joined")
    template: Mapped[ContractTemplate | None] = relationship()
    periods: Mapped[list["ContractPeriod"]] = relationship(
        back_populates="contract",
        cascade="all, delete-orphan",
        order_by="ContractPeriod.position",
        lazy="selectin",
    )


class ContractPeriod(Base):
    """A price period of the contract (e.g. "Periodo base", "Natale")."""

    __tablename__ = "contract_periods"

    id: Mapped[int] = mapped_column(primary_key=True)
    contract_id: Mapped[int] = mapped_column(
        ForeignKey("contracts.id", ondelete="CASCADE"), index=True
    )
    position: Mapped[int]
    label: Mapped[str] = mapped_column(String(80))
    weeks: Mapped[Decimal] = mapped_column(Numeric(6, 2))
    pricing: Mapped[Pricing] = mapped_column(enum_column(Pricing, "pricing"))
    # Amounts excluding VAT. With weekly pricing they are per week, with a lump
    # sum they cover the whole period.
    purchase_price: Mapped[Decimal] = mapped_column(Money)
    sale_price: Mapped[Decimal] = mapped_column(Money)
    is_christmas: Mapped[bool] = mapped_column(default=False)

    contract: Mapped[Contract] = relationship(back_populates="periods")
