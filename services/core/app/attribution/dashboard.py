"""The dashboard figures (ADR-0007, ADR-0021).

They work for any period, even across two years (from 09/10/2025 to
03/12/2026), and are compared with another period: the same one a year earlier,
or the one right before it with the same length.

- Revenue per center: the shares of issued invoices attributed to the center.
- Paid to centers: the shares of received invoices.
- Margin per center: revenue minus what was paid.
- Margin per operator (customer): their revenue minus their part of each
  center's costs, in proportion to the revenue they bring to that center. If an
  operator makes 30% of a center's revenue, they take 30% of its costs.
- Margin per sector: same as for operators, line by line, using the sector of
  each line.
- Recharges, services and fees stay apart: they are pass-through items or work,
  not rented space, so they do not enter the margins of centers, operators and
  sectors. They show up as "other items".
- Year-end forecasts live in the Projections section
  (app/attribution/projections.py).

The period is measured on the document date, like Fatture in Cloud does.
"""

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from enum import StrEnum

from sqlalchemy import exists, extract, func, select
from sqlalchemy.orm import Session, selectinload

from app.attribution import engine
from app.attribution.lines import LineKind
from app.attribution.models import LineAllocation, Sector
from app.contracts.models import ShoppingCenter
from app.costs import service as fixed_costs
from app.fic.models import Counterparty, Direction, Document, DocumentLine
from app.fic.sync import missing_years

ZERO = Decimal("0")
# Items kept out of the margins.
SEPARATE = (LineKind.RIADDEBITO, LineKind.SERVIZIO, LineKind.FEE)
NO_SECTOR = "Senza merceologia"
# A longer period is useless and would only keep the database busy.
LONGEST_PERIOD_DAYS = 366 * 10


class Compare(StrEnum):
    YEAR = "anno"  # same period, one year earlier
    PREVIOUS = "precedente"  # the days right before, as many as in the period
    NONE = "nessuno"


def compare_range(start: date, end: date, compare: Compare) -> tuple[date, date] | None:
    """The period to compare [start, end] with."""
    if compare == Compare.YEAR:
        return _year_before(start), _year_before(end)
    if compare == Compare.PREVIOUS:
        days = (end - start).days + 1
        return start - timedelta(days=days), start - timedelta(days=1)
    return None


def years_between(start: date, end: date) -> set[int]:
    return set(range(start.year, end.year + 1))


def _year_before(day: date) -> date:
    # February 29 of a leap year becomes February 28.
    try:
        return day.replace(year=day.year - 1)
    except ValueError:
        return day.replace(year=day.year - 1, day=28)


def month_starts(start: date, end: date) -> list[date]:
    """The first day of every month touched by the period, in order."""
    months = []
    current = start.replace(day=1)
    while current <= end:
        months.append(current)
        current = (current + timedelta(days=32)).replace(day=1)
    return months


@dataclass
class Figures:
    """Every total of a period."""

    revenue: dict[int, Decimal] = field(default_factory=lambda: defaultdict(Decimal))
    cost: dict[int, Decimal] = field(default_factory=lambda: defaultdict(Decimal))
    other_revenue: dict[int, Decimal] = field(default_factory=lambda: defaultdict(Decimal))
    other_cost: dict[int, Decimal] = field(default_factory=lambda: defaultdict(Decimal))
    # counterparty -> center -> revenue; sector -> center -> revenue
    by_operator: dict[int, dict[int, Decimal]] = field(
        default_factory=lambda: defaultdict(lambda: defaultdict(Decimal))
    )
    by_sector: dict[int | None, dict[int, Decimal]] = field(
        default_factory=lambda: defaultdict(lambda: defaultdict(Decimal))
    )
    # (direction, kept apart) -> total of the lines, attributed or not
    totals: dict[tuple[Direction, bool], Decimal] = field(
        default_factory=lambda: defaultdict(Decimal)
    )
    # Overheads: documents that belong to no center on purpose.
    overhead: dict[Direction, Decimal] = field(default_factory=lambda: defaultdict(Decimal))
    # first day of the month -> [revenue, costs]
    months: dict[date, list[Decimal]] = field(
        default_factory=lambda: defaultdict(lambda: [ZERO, ZERO])
    )

    def total(self, direction: Direction) -> Decimal:
        return self.totals[(direction, False)]

    def margin(self) -> Decimal:
        return self.total(Direction.ISSUED) - self.total(Direction.RECEIVED)

    def operator_margin(self, counterparty_id: int) -> Decimal:
        per_center = self.by_operator.get(counterparty_id, {})
        return sum(per_center.values(), ZERO) - cost_share(per_center, self.revenue, self.cost)

    def sector_margin(self, sector_id: int | None) -> Decimal:
        per_center = self.by_sector.get(sector_id, {})
        return sum(per_center.values(), ZERO) - cost_share(per_center, self.revenue, self.cost)


def figures(db: Session, start: date, end: date) -> Figures:
    in_range = Document.document_date.between(start, end)
    separate = DocumentLine.kind.in_(SEPARATE)
    result = Figures()

    # Shares by (center, direction, counterparty, sector, kept apart or not): a
    # single grouped query.
    for center_id, direction, counterparty_id, sector_id, is_separate, amount in db.execute(
        select(
            LineAllocation.shopping_center_id,
            Document.direction,
            Document.counterparty_id,
            DocumentLine.sector_id,
            separate,
            func.sum(LineAllocation.amount),
        )
        .join(DocumentLine, LineAllocation.document_line_id == DocumentLine.id)
        .join(Document, DocumentLine.document_id == Document.id)
        .where(in_range)
        .group_by(
            LineAllocation.shopping_center_id,
            Document.direction,
            Document.counterparty_id,
            DocumentLine.sector_id,
            separate,
        )
    ).all():
        if is_separate:
            target = result.other_revenue if direction == Direction.ISSUED else result.other_cost
            target[center_id] += amount
        elif direction == Direction.ISSUED:
            result.revenue[center_id] += amount
            result.by_sector[sector_id][center_id] += amount
            if counterparty_id:
                result.by_operator[counterparty_id][center_id] += amount
        else:
            result.cost[center_id] += amount

    # Totals and months come from the lines, not from the shares: the real
    # revenue, attributed or not. Year and month as numbers: date_trunc would
    # go through the time zone and could move the first of the month to the day
    # before.
    year = extract("year", Document.document_date)
    month = extract("month", Document.document_date)
    for year_number, month_number, direction, is_separate, amount in db.execute(
        select(year, month, Document.direction, separate, func.sum(DocumentLine.net_amount))
        .join(Document, DocumentLine.document_id == Document.id)
        .where(in_range)
        .group_by(year, month, Document.direction, separate)
    ).all():
        result.totals[(direction, is_separate)] += amount
        if not is_separate:
            index = 0 if direction == Direction.ISSUED else 1
            result.months[date(int(year_number), int(month_number), 1)][index] += amount
    # Overheads: documents of the period without any share, that the rules say
    # belong to no center.
    attributed = exists().where(
        LineAllocation.document_line_id == DocumentLine.id, DocumentLine.document_id == Document.id
    )
    loose = db.scalars(
        select(Document).options(selectinload(Document.lines)).where(in_range, ~attributed)
    ).all()
    if loose:
        rules = engine.load_rules(db)
        for document in loose:
            if engine.is_overhead(document, rules):
                result.overhead[document.direction] += sum(
                    (line.net_amount for line in document.lines if line.kind not in SEPARATE), ZERO
                )
    return result


def build(
    db: Session,
    start: date,
    end: date,
    compare: Compare = Compare.YEAR,
    today: date | None = None,
) -> dict:
    today = today or date.today()
    current = figures(db, start, end)
    other_range = compare_range(start, end, compare)
    previous = figures(db, *other_range) if other_range else None
    # The company's fixed costs (ADR-0022) weigh on the company and monthly
    # margins, not on the centers: they belong to no center.
    fixed = fixed_costs.by_month(db, start, end)
    previous_fixed = fixed_costs.by_month(db, *other_range) if other_range else {}
    fixed_total = sum(fixed.values(), ZERO)

    names = dict(db.execute(select(ShoppingCenter.id, ShoppingCenter.name)).all())
    center_ids = sorted(
        set(current.revenue)
        | set(current.cost)
        | set(current.other_revenue)
        | set(current.other_cost),
        key=lambda c: names.get(c, ""),
    )
    centers = [
        {
            "id": center_id,
            "name": names.get(center_id, "?"),
            "revenue": current.revenue[center_id],
            "cost": current.cost[center_id],
            "margin": current.revenue[center_id] - current.cost[center_id],
            "other_revenue": current.other_revenue[center_id],
            "other_cost": current.other_cost[center_id],
            "previous_margin": (
                previous.revenue[center_id] - previous.cost[center_id] if previous else None
            ),
        }
        for center_id in center_ids
    ]

    operator_names = dict(
        db.execute(
            select(Counterparty.id, Counterparty.name).where(
                Counterparty.id.in_(current.by_operator)
            )
        ).all()
    )
    # On FIC the same operator can have two contacts with the same name: on the
    # dashboard they are one operator.
    merged: dict[str, dict] = {}
    for counterparty_id, per_center in current.by_operator.items():
        revenue = sum(per_center.values(), ZERO)
        share = cost_share(per_center, current.revenue, current.cost)
        name = operator_names.get(counterparty_id, "?")
        entry = merged.setdefault(
            name,
            {
                "name": name,
                "revenue": ZERO,
                "cost_share": ZERO,
                "margin": ZERO,
                "previous_margin": None,
            },
        )
        entry["revenue"] += revenue
        entry["cost_share"] += share
        entry["margin"] += revenue - share
        if previous and counterparty_id in previous.by_operator:
            before = _cents(previous.operator_margin(counterparty_id))
            entry["previous_margin"] = (entry["previous_margin"] or ZERO) + before
    operators = list(merged.values())
    operators.sort(key=lambda op: op["margin"], reverse=True)

    sector_names = dict(db.execute(select(Sector.id, Sector.name)).all())
    sectors = []
    for sector_id, per_center in current.by_sector.items():
        revenue = sum(per_center.values(), ZERO)
        share = cost_share(per_center, current.revenue, current.cost)
        sectors.append(
            {
                "name": sector_names.get(sector_id, NO_SECTOR) if sector_id else NO_SECTOR,
                "revenue": revenue,
                "cost_share": share,
                "margin": revenue - share,
                "previous_margin": (
                    _cents(previous.sector_margin(sector_id))
                    if previous and sector_id in previous.by_sector
                    else None
                ),
            }
        )
    sectors.sort(key=lambda sector: sector["revenue"], reverse=True)

    # The months of the period, each next to its comparison month (same
    # position in the list: with "previous year" it is the same month a year
    # earlier).
    current_months = month_starts(start, end)
    previous_months = month_starts(*other_range) if other_range else []
    months = []
    for index, first_day in enumerate(current_months):
        revenue, cost = current.months[first_day]
        month_fixed = fixed.get(first_day, ZERO)
        last_day = (first_day + timedelta(days=32)).replace(day=1) - timedelta(days=1)
        before = previous_months[index] if index < len(previous_months) else None
        months.append(
            {
                "month": first_day.strftime("%Y-%m"),
                "revenue": revenue,
                "cost": cost + month_fixed,
                "fixed_cost": month_fixed,
                "margin": revenue - cost - month_fixed,
                "previous_margin": (
                    previous.months[before][0]
                    - previous.months[before][1]
                    - previous_fixed.get(before, ZERO)
                    if previous and before
                    else None
                ),
                # Partial month: the period starts or ends in the middle of it,
                # or it is not over yet. Take the comparison with a grain of
                # salt.
                "partial": first_day < start or last_day > end or last_day >= today,
            }
        )

    attributed_revenue = sum(current.revenue.values(), ZERO)
    attributed_cost = sum(current.cost.values(), ZERO)
    revenue = current.total(Direction.ISSUED)
    cost = current.total(Direction.RECEIVED)
    return {
        "start": start,
        "end": end,
        "compare": compare.value,
        "compare_start": other_range[0] if other_range else None,
        "compare_end": other_range[1] if other_range else None,
        # Years of the period or of the comparison never imported from FIC.
        "missing_years": missing_years(
            db,
            years_between(start, end) | (years_between(*other_range) if other_range else set()),
            today,
        ),
        "kpi": {
            "revenue": revenue,
            # Purchase invoices plus fixed costs: Revenue - Costs = Margin.
            "cost": cost + fixed_total,
            "fixed_cost": fixed_total,
            "margin": revenue - cost - fixed_total,
            "unattributed_revenue": revenue
            - attributed_revenue
            - current.overhead[Direction.ISSUED],
            "unattributed_cost": cost - attributed_cost - current.overhead[Direction.RECEIVED],
            "overhead_revenue": current.overhead[Direction.ISSUED],
            "overhead_cost": current.overhead[Direction.RECEIVED],
            "other_revenue": current.totals[(Direction.ISSUED, True)],
            "other_cost": current.totals[(Direction.RECEIVED, True)],
            "previous_revenue": previous.total(Direction.ISSUED) if previous else None,
            "previous_cost": (
                previous.total(Direction.RECEIVED) + sum(previous_fixed.values(), ZERO)
                if previous
                else None
            ),
            "previous_margin": (
                previous.margin() - sum(previous_fixed.values(), ZERO) if previous else None
            ),
        },
        "centers": centers,
        "operators": operators,
        "sectors": sectors,
        "months": months,
    }


def first_document_date(db: Session) -> date | None:
    return db.scalar(select(func.min(Document.document_date)))


def cost_share(
    per_center: dict[int, Decimal], revenue: dict[int, Decimal], cost: dict[int, Decimal]
) -> Decimal:
    """The share of the centers' costs that belongs to whoever brings in that
    revenue: 30% of a center's revenue means 30% of its costs.
    """
    share = sum(
        (cost[c] * amount / revenue[c] for c, amount in per_center.items() if revenue.get(c)),
        ZERO,
    )
    return _cents(share)


def _cents(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.01"))
