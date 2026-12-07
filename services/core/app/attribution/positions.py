"""Positions derived from the invoices: who, where, with which brand, for how
long (ADR-0025).

A position is an operator in a center with a brand. Its rent lines, sorted by
period, form continuous stretches (a one-week gap does not break them): each
stretch is a "contract" as seen from the invoices.

- **Christmas market**: the stretch falls in the Christmas period (starts in
  October or later, includes Christmas, ends by January) or all its lines talk
  about Christmas.
- **Fixed**: the stretch lasts at least a year.
- **Temporary space**: everything else, that is contracts under a year.
- **Manual choice**: if the invoices give the wrong type, the Spot page can
  make it fixed (or temporary again); it beats the rules above, except for
  Christmas markets.

To see whether a contract goes past a year, the invoices of the previous and
following year are checked too, when they have been imported.
"""

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from enum import StrEnum

from sqlalchemy import extract, func, select
from sqlalchemy.orm import Session

from app.attribution.lines import LineKind, is_christmas_period, merge
from app.attribution.models import LineAllocation, PositionChoice, Sector
from app.contracts.models import ShoppingCenter
from app.fic.models import Counterparty, Direction, Document, DocumentLine

# 52 weeks: a yearly contract "dal 01/06 al 30/05" is fixed.
FIXED_DAYS = 360


class PositionKind(StrEnum):
    FISSO = "fisso"
    TEMPORANEO = "temporaneo"
    NATALE = "natale"


@dataclass
class Row:
    start: date | None
    end: date | None
    christmas: bool
    amount: Decimal
    document_date: date
    sector_id: int | None


@dataclass
class Stretch:
    start: date | None
    end: date | None
    rows: list[Row] = field(default_factory=list)


def build(db: Session, year: int) -> list[dict]:
    rows = db.execute(
        select(
            Document.counterparty_id,
            LineAllocation.shopping_center_id,
            DocumentLine.brand,
            DocumentLine.sector_id,
            DocumentLine.period_start,
            DocumentLine.period_end,
            DocumentLine.christmas,
            LineAllocation.amount,
            Document.document_date,
        )
        .join(DocumentLine, LineAllocation.document_line_id == DocumentLine.id)
        .join(Document, DocumentLine.document_id == Document.id)
        .where(
            Document.direction == Direction.ISSUED,
            DocumentLine.kind == LineKind.CANONE,
            extract("year", Document.document_date).between(year - 1, year + 1),
        )
    ).all()
    # The last issued invoice imported: a contract still open on that date is
    # ongoing and might become fixed with the next invoices.
    last_invoice = db.scalar(
        select(func.max(Document.document_date)).where(Document.direction == Direction.ISSUED)
    )

    groups: dict[tuple[int | None, int, str | None], list[Row]] = defaultdict(list)
    for party, center, brand, sector, start, end, christmas, amount, doc_date in rows:
        groups[(party, center, brand)].append(Row(start, end, christmas, amount, doc_date, sector))

    names = dict(db.execute(select(Counterparty.id, Counterparty.name)).all())
    centers = dict(db.execute(select(ShoppingCenter.id, ShoppingCenter.name)).all())
    sectors = dict(db.execute(select(Sector.id, Sector.name)).all())
    choices = {
        (c.counterparty_id, c.shopping_center_id, c.brand, c.start): PositionKind(c.kind)
        for c in db.scalars(select(PositionChoice)).all()
    }

    result = []
    for (party, center, brand), group in groups.items():
        for stretch in stretches(group):
            in_year = [row for row in stretch.rows if row.document_date.year == year]
            touches_year = stretch.start is not None and (
                stretch.start <= date(year, 12, 31) and stretch.end >= date(year, 1, 1)
            )
            if not in_year and not touches_year:
                continue
            sector_ids = {row.sector_id for row in stretch.rows if row.sector_id}
            kind = kind_of(stretch)
            chosen = choices.get((party, center, brand or "", stretch.start))
            if kind == PositionKind.NATALE:
                chosen = None
            result.append(
                {
                    "operator": names.get(party, "?") if party else "?",
                    "counterparty_id": party,
                    "center": centers.get(center, "?"),
                    "center_id": center,
                    "brand": brand,
                    "sector": sectors.get(next(iter(sector_ids))) if len(sector_ids) == 1 else None,
                    "kind": chosen or kind,
                    "chosen": chosen is not None,
                    "start": stretch.start,
                    "end": stretch.end,
                    "days": days(stretch),
                    "ongoing": ongoing(stretch, last_invoice),
                    "amount": sum((row.amount for row in in_year), Decimal("0")),
                }
            )
    result.sort(key=lambda p: (p["center"], p["operator"], p["start"] or date.min))
    return result


def stretches(rows: list[Row]) -> list[Stretch]:
    """Split the lines into continuous stretches. Lines without a period
    (deposits without dates, refunds, "periodo natalizio") go to the stretch
    closest to the invoice date; if the position has no dated stretch, to a
    stretch without dates.
    """
    dated = [row for row in rows if row.start and row.end]
    result = [Stretch(start, end) for start, end in merge([(r.start, r.end) for r in dated])]
    for row in dated:
        next(s for s in result if s.start <= row.start <= s.end).rows.append(row)
    for row in rows:
        if row.start and row.end:
            continue
        target = closest(result, row.document_date, refund=row.amount < 0)
        if target is None:
            target = next((s for s in result if s.start is None), None)
        if target is None:
            target = Stretch(None, None)
            result.append(target)
        target.rows.append(row)
    return result


def closest(stretches_: list[Stretch], day: date, refund: bool) -> Stretch | None:
    """The stretch that contains the day. Otherwise, for a deposit, the first
    one that starts later (you pay before); for a refund, the last one that
    ended earlier (you get it back after).
    """
    dated = [s for s in stretches_ if s.start and s.end]
    containing = [s for s in dated if s.start <= day <= s.end]
    if containing:
        return containing[0]
    after = min((s for s in dated if s.start > day), key=lambda s: s.start, default=None)
    before = max((s for s in dated if s.end < day), key=lambda s: s.end, default=None)
    return (before or after) if refund else (after or before)


def ongoing(stretch: Stretch, last_invoice: date | None) -> bool:
    """Still open at the last imported invoice: the contract may go on."""
    if stretch.end is None or last_invoice is None:
        return False
    return stretch.end >= last_invoice


def days(stretch: Stretch) -> int:
    if stretch.start is None or stretch.end is None:
        return 0
    return (stretch.end - stretch.start).days + 1


def kind_of(stretch: Stretch) -> PositionKind:
    if stretch.start and stretch.end and is_christmas_period(stretch.start, stretch.end):
        return PositionKind.NATALE
    if stretch.rows and all(row.christmas for row in stretch.rows):
        return PositionKind.NATALE
    if days(stretch) >= FIXED_DAYS:
        return PositionKind.FISSO
    return PositionKind.TEMPORANEO
