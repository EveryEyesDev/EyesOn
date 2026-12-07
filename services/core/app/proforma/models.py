"""Proforma: the payment request to the operator before the invoice (ADR-0024).

Business flow: signed contract -> proforma -> payment -> invoice. The app
prepares the proforma, issues it on Fatture in Cloud only when a user asks, and
tracks its status. It NEVER creates the invoice: accounting issues it from FIC
and here it is marked as "fatturato".
"""

from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum

from sqlalchemy import BigInteger, Date, DateTime, ForeignKey, Numeric, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.contracts.models import Contract
from app.database import Base, Money, enum_column


class ProformaStatus(StrEnum):
    BOZZA = "bozza"  # only in the app
    EMESSO = "emesso"  # created on FIC
    PAGATO = "pagato"  # payment received (by hand or from the bank statement)
    FATTURATO = "fatturato"  # the invoice was issued from FIC
    ANNULLATO = "annullato"


class ProformaSettings(Base):
    """The proforma template: values used for every new proforma. A single row."""

    __tablename__ = "proforma_settings"

    id: Mapped[int] = mapped_column(primary_key=True)
    vat_rate: Mapped[Decimal] = mapped_column(Numeric(5, 2), default=Decimal("22"))
    # On FIC the VAT rate is given by its id (the company's VAT rate table),
    # not by the percentage.
    fic_vat_id: Mapped[int] = mapped_column(default=0)
    payment_days: Mapped[int] = mapped_column(default=15)
    # Line text, with the same placeholders as contracts plus [Periodo].
    line_template: Mapped[str] = mapped_column(
        Text,
        default="Utilizzo postazione [Postazione] presso [Centro commerciale] - [Periodo]",
    )
    # Notes at the bottom of the proforma (e.g. bank details for the transfer).
    notes: Mapped[str] = mapped_column(Text, default="")


class Proforma(Base):
    __tablename__ = "proformas"

    id: Mapped[int] = mapped_column(primary_key=True)
    contract_id: Mapped[int] = mapped_column(
        ForeignKey("contracts.id", ondelete="RESTRICT"), index=True
    )
    status: Mapped[ProformaStatus] = mapped_column(
        enum_column(ProformaStatus, "proforma_status"), default=ProformaStatus.BOZZA
    )
    description: Mapped[str] = mapped_column(Text)
    issue_date: Mapped[date] = mapped_column(Date)
    due_date: Mapped[date] = mapped_column(Date, index=True)
    amount_net: Mapped[Decimal] = mapped_column(Money)
    vat_rate: Mapped[Decimal] = mapped_column(Numeric(5, 2))
    amount_gross: Mapped[Decimal] = mapped_column(Money)
    # FIC data after issuing.
    fic_id: Mapped[int | None] = mapped_column(BigInteger, unique=True)
    fic_number: Mapped[str | None] = mapped_column(String(64))
    issued_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    paid_on: Mapped[date | None] = mapped_column(Date)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    contract: Mapped[Contract] = relationship(lazy="joined")
