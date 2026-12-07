"""The company's fixed costs (ADR-0022): the ones that do not come from the
centers' invoices (salaries, office, accountant, insurance...).

Every cost has a category (picked or created on the spot) and is either:
- recurring: an amount that repeats every one, two, three, six or twelve
  months, from a start date to an end date (optional: without an end it goes
  on);
- one-off: a single amount on a date.
"""

from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum

from sqlalchemy import Date, DateTime, ForeignKey, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base, Money, enum_column


class CostKind(StrEnum):
    RICORRENTE = "ricorrente"
    OCCASIONALE = "occasionale"


class Frequency(StrEnum):
    MENSILE = "mensile"
    BIMESTRALE = "bimestrale"
    TRIMESTRALE = "trimestrale"
    SEMESTRALE = "semestrale"
    ANNUALE = "annuale"


# Every how many months it repeats.
MONTHS = {
    Frequency.MENSILE: 1,
    Frequency.BIMESTRALE: 2,
    Frequency.TRIMESTRALE: 3,
    Frequency.SEMESTRALE: 6,
    Frequency.ANNUALE: 12,
}


class CostCategory(Base):
    __tablename__ = "cost_categories"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(80), unique=True)


class FixedCost(Base):
    __tablename__ = "fixed_costs"

    id: Mapped[int] = mapped_column(primary_key=True)
    description: Mapped[str] = mapped_column(String(200))
    # RESTRICT: a category with costs cannot be deleted.
    category_id: Mapped[int] = mapped_column(
        ForeignKey("cost_categories.id", ondelete="RESTRICT"), index=True
    )
    amount: Mapped[Decimal] = mapped_column(Money)
    kind: Mapped[CostKind] = mapped_column(enum_column(CostKind, "cost_kind"))
    # Recurring costs only.
    frequency: Mapped[Frequency | None] = mapped_column(enum_column(Frequency, "cost_frequency"))
    # For one-off costs it is the date of the cost.
    start_date: Mapped[date] = mapped_column(Date)
    end_date: Mapped[date | None] = mapped_column(Date)
    notes: Mapped[str | None] = mapped_column(Text)
    # Created from a bank movement: unlinking the movement removes the cost, so
    # no cost is left without its payment.
    from_bank: Mapped[bool] = mapped_column(default=False, server_default="false")
    # Imported from a payslip or an F24 form (ADR-0022): "busta:…" or "f24:…".
    # The fingerprint never holds the tax code in clear; it is unique, so the
    # same document does not become two costs.
    import_key: Mapped[str | None] = mapped_column(String(80), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    category: Mapped[CostCategory] = relationship(lazy="joined")
