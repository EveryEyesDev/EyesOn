"""Payment reminder (dunning) emails (ADR-0011): templates, sent emails and the
automatic sending setting.
"""

from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, String, Text, false, func
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class DunningTemplate(Base):
    """A dunning template: subject and body with placeholders ({operatore},
    {documento}, {residuo}...), chosen by the staff.
    """

    __tablename__ = "dunning_templates"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(80), unique=True)
    subject: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class DunningEmail(Base):
    """A sent reminder: to whom, for what, with which text, when, by whom. Only
    emails accepted by Resend are saved.
    """

    __tablename__ = "dunning_emails"

    id: Mapped[int] = mapped_column(primary_key=True)
    # The receivable item ("fattura:12", "proforma-fic:3"...).
    item_key: Mapped[str] = mapped_column(String(40), index=True)
    counterparty_id: Mapped[int | None] = mapped_column(
        ForeignKey("counterparties.id", ondelete="SET NULL")
    )
    document_label: Mapped[str] = mapped_column(String(120))
    to_email: Mapped[str] = mapped_column(String(254))
    subject: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(Text)
    template_id: Mapped[int | None] = mapped_column(
        ForeignKey("dunning_templates.id", ondelete="SET NULL")
    )
    # The message id on Resend: useful to look it up in their dashboard.
    provider_id: Mapped[str | None] = mapped_column(String(100))
    # Sent by the server with nobody in front of it: sent_by_id is empty.
    automatic: Mapped[bool] = mapped_column(Boolean, server_default=false(), default=False)
    sent_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    sent_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )


class DunningSettings(Base):
    """Automatic dunning. A single row, off until the staff turns it on from the Solleciti page."""

    __tablename__ = "dunning_settings"

    id: Mapped[int] = mapped_column(primary_key=True)
    auto_enabled: Mapped[bool] = mapped_column(Boolean, server_default=false(), default=False)
    # First reminder after this many days overdue, the second this many days
    # after the first (even if the first was sent by hand).
    first_after_days: Mapped[int] = mapped_column(default=7)
    repeat_after_days: Mapped[int] = mapped_column(default=15)
    updated_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
