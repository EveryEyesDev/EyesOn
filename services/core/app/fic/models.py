"""Tables for the data that comes from Fatture in Cloud (ADR-0006).

We keep a local copy: charts and calculations never query FIC live. Every row
keeps its FIC id, so a new import updates instead of duplicating.
"""

from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any

from sqlalchemy import (
    BigInteger,
    Date,
    DateTime,
    ForeignKey,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.attribution.lines import LineKind
from app.database import Base, Money, enum_column


class Direction(StrEnum):
    # Invoices issued by the company (sales) or received by it (purchases).
    ISSUED = "issued"
    RECEIVED = "received"


class FicConnection(Base):
    """The link to the Fatture in Cloud account. A single row."""

    __tablename__ = "fic_connection"

    id: Mapped[int] = mapped_column(primary_key=True)
    # Encrypted OAuth tokens: whoever had them could read every invoice.
    access_token_encrypted: Mapped[str] = mapped_column(Text)
    refresh_token_encrypted: Mapped[str] = mapped_column(Text)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    company_id: Mapped[int | None] = mapped_column(BigInteger)
    company_name: Mapped[str | None] = mapped_column(String(255))
    # Every company the account can access, so one can be picked.
    companies: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    connected_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    connected_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class OAuthState(Base):
    """The "ticket" that ties the start of the connection to the return from
    FIC.

    When FIC sends the browser back to the app, the session cookie does not
    travel (it is SameSite=Strict and the navigation starts on another site).
    The state parameter, random and valid once for 10 minutes, proves that the
    return matches a connection started by an admin.
    """

    __tablename__ = "oauth_states"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)  # SHA-256 hash
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class Counterparty(Base):
    """A customer (operator) or a supplier (shopping center, services) on FIC."""

    __tablename__ = "counterparties"
    __table_args__ = (UniqueConstraint("fic_id", "is_supplier", name="uq_counterparties_fic"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    fic_id: Mapped[int | None] = mapped_column(BigInteger)
    is_supplier: Mapped[bool] = mapped_column(default=False)
    name: Mapped[str] = mapped_column(String(255))
    vat_number: Mapped[str | None] = mapped_column(String(32))
    tax_code: Mapped[str | None] = mapped_column(String(32))
    # The contact's email on FIC (or the certified email, if missing), read at
    # every import.
    email: Mapped[str | None] = mapped_column(String(254))
    # The dunning email chosen in the app (ADR-0011): it beats the FIC one and
    # the import does not touch it.
    dunning_email: Mapped[str | None] = mapped_column(String(254))


class Document(Base):
    """An invoice, credit note or expense imported from FIC."""

    __tablename__ = "documents"
    __table_args__ = (UniqueConstraint("direction", "fic_id", name="uq_documents_fic"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    fic_id: Mapped[int] = mapped_column(BigInteger)
    direction: Mapped[Direction] = mapped_column(enum_column(Direction, "direction"))
    # The type as FIC calls it: invoice, credit_note, expense,
    # passive_credit_note...
    doc_type: Mapped[str] = mapped_column(String(30))
    number: Mapped[str | None] = mapped_column(String(64))
    document_date: Mapped[date] = mapped_column(Date, index=True)
    counterparty_id: Mapped[int | None] = mapped_column(
        ForeignKey("counterparties.id", ondelete="SET NULL"), index=True
    )
    # Credit notes are stored with negative amounts: the sums are already
    # right.
    amount_net: Mapped[Decimal] = mapped_column(Money)
    amount_vat: Mapped[Decimal] = mapped_column(Money)
    amount_gross: Mapped[Decimal] = mapped_column(Money)
    description: Mapped[str | None] = mapped_column(Text)
    # The category typed by hand on FIC for expenses ("locazione ametista").
    # Only used when the document text names no center.
    category: Mapped[str | None] = mapped_column(String(255))
    # Electronic invoice: the XML file sometimes says more than the lines on
    # FIC (full descriptions, contract code). For documents that stay without a
    # center its useful text is saved, read only once.
    einvoice: Mapped[bool] = mapped_column(default=False)
    einvoice_text: Mapped[str | None] = mapped_column(Text)
    einvoice_read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # The document installments on FIC (ADR-0009): the next unpaid due date (or
    # the last one, if all are paid) and how much FIC already marks as paid.
    due_date: Mapped[date | None] = mapped_column(Date)
    fic_paid: Mapped[Decimal] = mapped_column(Money, default=Decimal("0"))
    # Invoice created from a proforma on FIC ("original_document"): the FIC id
    # of that proforma, so the proforma is not counted twice.
    original_proforma_fic_id: Mapped[int | None] = mapped_column(BigInteger, index=True)
    imported_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    counterparty: Mapped[Counterparty | None] = relationship(lazy="joined")
    lines: Mapped[list["DocumentLine"]] = relationship(
        back_populates="document", cascade="all, delete-orphan", order_by="DocumentLine.position"
    )


class DocumentLine(Base):
    """An invoice line. Attribution to shopping centers works per line
    (ADR-0007): one invoice can concern several centers.
    """

    __tablename__ = "document_lines"

    id: Mapped[int] = mapped_column(primary_key=True)
    document_id: Mapped[int] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), index=True
    )
    position: Mapped[int]
    description: Mapped[str] = mapped_column(Text)
    quantity: Mapped[Decimal] = mapped_column(Numeric(14, 4))
    net_amount: Mapped[Decimal] = mapped_column(Money)
    vat_rate: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    # What the app understands from the line text. Recomputed from scratch
    # along with the attribution to centers, so it is never edited by hand.
    kind: Mapped[LineKind] = mapped_column(
        enum_column(LineKind, "line_kind"), default=LineKind.ALTRO
    )
    period_start: Mapped[date | None] = mapped_column(Date)
    period_end: Mapped[date | None] = mapped_column(Date)
    christmas: Mapped[bool] = mapped_column(default=False)
    # The sector of the line and the keyword (the brand) that decided it.
    sector_id: Mapped[int | None] = mapped_column(
        ForeignKey("sectors.id", ondelete="SET NULL"), index=True
    )
    brand: Mapped[str | None] = mapped_column(String(80))

    document: Mapped[Document] = relationship(back_populates="lines")


class FicProforma(Base):
    """A proforma issued on FIC, even if it was not created in the app.

    Only used for receivables: no lines and no attribution to centers, because
    margins are computed on invoices. When it becomes an invoice (the invoice
    references it in "original_document") it leaves the list and the invoice
    stays.
    """

    __tablename__ = "fic_proformas"

    id: Mapped[int] = mapped_column(primary_key=True)
    fic_id: Mapped[int] = mapped_column(BigInteger, unique=True)
    number: Mapped[str | None] = mapped_column(String(64))
    document_date: Mapped[date] = mapped_column(Date, index=True)
    counterparty_id: Mapped[int | None] = mapped_column(
        ForeignKey("counterparties.id", ondelete="SET NULL"), index=True
    )
    description: Mapped[str | None] = mapped_column(Text)
    amount_gross: Mapped[Decimal] = mapped_column(Money)
    due_date: Mapped[date | None] = mapped_column(Date)
    fic_paid: Mapped[Decimal] = mapped_column(Money, default=Decimal("0"))
    imported_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    counterparty: Mapped[Counterparty | None] = relationship(lazy="joined")


class SyncRun(Base):
    """A sync with FIC: when, how it went, how many documents."""

    __tablename__ = "fic_sync_runs"

    id: Mapped[int] = mapped_column(primary_key=True)
    year: Mapped[int]
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(20), default="running")
    documents: Mapped[int] = mapped_column(default=0)
    error: Mapped[str | None] = mapped_column(Text)
    started_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
