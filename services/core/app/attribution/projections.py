"""Projections: year-end forecast and Christmas markets (ADR-0021).

Modelled on the forecasting spreadsheet the business used before: for each
center the expected cost, sales, profit and Christmas profit, next to what the
invoices already issued and received say.

Forecast of the margin of year Y, as of today:

1. **Already invoiced, by accrual.** Every rent line counts on the days it
   covers (period read from the line): a December invoice for January rent
   counts in January. That way deposits invoiced in advance are not counted
   twice together with the contracts. Lines without a period count in the
   invoice month. Recharges, services and fees stay out, as in the margins.
2. **Contracts still to invoice.** For each contract that is not cancelled,
   only the part that falls in the year and is not already covered by invoices
   to the same operator in the same center (days after the last invoiced day).
   Signed contracts on one side, negotiations (draft or awaiting signature) on
   the other.
3. **Estimate for fixed positions without a contract.** A fixed position still
   running, with no contract in the app, keeps the same revenue per day until
   31/12; its cost follows the center's cost to revenue ratio. It is an
   estimate and it says so.
4. **Company fixed costs** (Fixed costs section, ADR-0022): the ones falling in
   the year are subtracted, recurring and one-off.

Contracts are measured in days: a 100-day contract with 40 days still to
invoice brings 40% of its amount.
"""

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.attribution import positions
from app.attribution.dashboard import SEPARATE
from app.attribution.lines import LineKind, is_christmas_period
from app.attribution.models import LineAllocation
from app.contracts.calc import (
    contract_totals,
    overlap_days,
    period_amounts,
    scaled,
    share_between,
)
from app.contracts.models import Contract, ContractKind, ContractStatus, ShoppingCenter
from app.costs import service as fixed_costs
from app.fic.models import Direction, Document, DocumentLine
from app.fic.sync import missing_years

ZERO = Decimal("0")
CENT = Decimal("0.01")
# A fixed position without invoices for longer than this is no longer running.
STALE_DAYS = 45


def cents(value: Decimal) -> Decimal:
    return value.quantize(CENT)


def spread(amount: Decimal, start: date, end: date) -> dict[tuple[int, int], Decimal]:
    """Split an amount across the months it covers, in proportion to the days."""
    total = (end - start).days + 1
    result: dict[tuple[int, int], Decimal] = {}
    current = start
    while current <= end:
        next_month = (current.replace(day=1) + timedelta(days=32)).replace(day=1)
        last = min(end, next_month - timedelta(days=1))
        result[(current.year, current.month)] = (
            amount * Decimal((last - current).days + 1) / Decimal(total)
        )
        current = next_month
    return result


@dataclass
class Competence:
    """Accrual margin: (year, month) -> center -> [revenue, costs]."""

    months: dict[tuple[int, int], dict[int, list[Decimal]]] = field(
        default_factory=lambda: defaultdict(lambda: defaultdict(lambda: [ZERO, ZERO]))
    )
    # (customer, center) -> last day covered by invoices
    covered_until: dict[tuple[int, int], date] = field(default_factory=dict)

    def year(self, year: int, until: date | None = None) -> dict[int, list[Decimal]]:
        """Revenue and costs per center in the year, up to and including a month."""
        result: dict[int, list[Decimal]] = defaultdict(lambda: [ZERO, ZERO])
        for (y, m), centers in self.months.items():
            if y != year or (until and (y, m) > (until.year, until.month)):
                continue
            for center, (revenue, cost) in centers.items():
                result[center][0] += revenue
                result[center][1] += cost
        return result

    def month_margin(self, year: int, month: int) -> Decimal:
        return sum((r - c for r, c in self.months.get((year, month), {}).values()), ZERO)


def competence(
    db: Session, first_year: int, last_year: int, center_id: int | None = None
) -> Competence:
    """The document shares, split across the months of the period they cover.
    With center_id, only the shares of that center.
    """
    result = Competence()
    only = [LineAllocation.shopping_center_id == center_id] if center_id else []
    rows = db.execute(
        select(
            LineAllocation.shopping_center_id,
            LineAllocation.amount,
            Document.direction,
            Document.counterparty_id,
            Document.document_date,
            DocumentLine.period_start,
            DocumentLine.period_end,
            DocumentLine.kind,
        )
        .join(DocumentLine, LineAllocation.document_line_id == DocumentLine.id)
        .join(Document, DocumentLine.document_id == Document.id)
        # One year before and one after: invoices sent early or late.
        .where(
            Document.document_date.between(date(first_year - 1, 1, 1), date(last_year + 1, 12, 31)),
            *only,
        )
    ).all()
    for center, amount, direction, party, when, start, end, kind in rows:
        if kind in SEPARATE:
            continue
        index = 0 if direction == Direction.ISSUED else 1
        if start and end and start <= end:
            for key, part in spread(amount, start, end).items():
                result.months[key][center][index] += part
            if direction == Direction.ISSUED and kind == LineKind.CANONE and party:
                key = (party, center)
                result.covered_until[key] = max(result.covered_until.get(key, end), end)
        else:
            result.months[(when.year, when.month)][center][index] += amount
    return result


def build(db: Session, year: int, today: date | None = None, center_id: int | None = None) -> dict:
    """The forecast for the year; with center_id, for that center only."""
    today = today or date.today()
    year_start, year_end = date(year, 1, 1), date(year, 12, 31)
    comp = competence(db, year - 2, year, center_id)
    names = dict(db.execute(select(ShoppingCenter.id, ShoppingCenter.name)).all())

    # 1. Already invoiced by accrual: up to today and for later months
    #    (advances).
    actual = comp.year(year)
    to_date = (
        comp.year(year, until=today) if today.year == year else (actual if today > year_end else {})
    )
    per_center: dict[int, dict[str, Decimal]] = defaultdict(lambda: defaultdict(Decimal))
    for center, (revenue, cost) in actual.items():
        per_center[center]["actual_revenue"] += revenue
        per_center[center]["actual_cost"] += cost

    # 2. Contracts: the part of the year not invoiced yet.
    contracts = db.scalars(
        select(Contract).where(
            Contract.status != ContractStatus.ANNULLATO,
            Contract.start_date <= year_end,
            Contract.end_date >= year_start,
            *([Contract.shopping_center_id == center_id] if center_id else []),
        )
    ).all()
    signed = {"revenue": ZERO, "cost": ZERO, "count": 0}
    pending = {"revenue": ZERO, "cost": ZERO, "count": 0}
    with_contract: set[tuple[int, int]] = set()
    for contract in contracts:
        center = contract.shopping_center_id
        covered = (
            comp.covered_until.get((contract.client_id, center)) if contract.client_id else None
        )
        if contract.client_id:
            with_contract.add((contract.client_id, center))
        start = max(year_start, covered + timedelta(days=1)) if covered else year_start
        part = scaled(contract_totals(contract), share_between(contract, start, year_end))
        bucket = signed if contract.status == ContractStatus.FIRMATO else pending
        bucket["revenue"] += part.sale
        bucket["cost"] += part.cost
        bucket["count"] += 1
        if contract.status == ContractStatus.FIRMATO:
            per_center[center]["contract_revenue"] += part.sale
            per_center[center]["contract_cost"] += part.cost

    # 3. Running fixed positions without a contract: same revenue per day.
    estimate = {"revenue": ZERO, "cost": ZERO, "count": 0}
    if today.year == year:
        for position in positions.build(db, year):
            key = (position["counterparty_id"], position["center_id"])
            end = position["end"]
            if (
                (center_id and position["center_id"] != center_id)
                or position["kind"] != positions.PositionKind.FISSO
                or key in with_contract
                or not end
                or not position["start"]
                or end < today - timedelta(days=STALE_DAYS)
                or end >= year_end
            ):
                continue
            days_in_year = overlap_days(position["start"], end, year_start, year_end)
            if days_in_year <= 0:
                continue
            daily = position["amount"] / Decimal(days_in_year)
            # From the day after the last invoiced one to 31/12.
            remaining = (year_end - end).days
            revenue = daily * remaining
            center_revenue, center_cost = actual.get(position["center_id"], [ZERO, ZERO])
            cost = revenue * center_cost / center_revenue if center_revenue else ZERO
            estimate["revenue"] += revenue
            estimate["cost"] += cost
            estimate["count"] += 1
            per_center[position["center_id"]]["estimate_revenue"] += revenue
            per_center[position["center_id"]]["estimate_cost"] += cost

    actual_revenue = sum((v[0] for v in actual.values()), ZERO)
    actual_cost = sum((v[1] for v in actual.values()), ZERO)
    to_date_margin = sum((v[0] - v[1] for v in to_date.values()), ZERO)
    actual_margin = actual_revenue - actual_cost
    forecast_revenue = actual_revenue + signed["revenue"] + estimate["revenue"]
    forecast_cost = actual_cost + signed["cost"] + estimate["cost"]
    forecast = (
        actual_margin
        + (signed["revenue"] - signed["cost"])
        + (estimate["revenue"] - estimate["cost"])
    )
    # The company's fixed costs that fall in the year (ADR-0022).
    year_fixed = fixed_costs.year_total(db, year)
    previous_fixed = fixed_costs.year_total(db, year - 1)
    previous = comp.year(year - 1)
    previous_margin = sum((r - c for r, c in previous.values()), ZERO)

    centers = []
    for center, values in per_center.items():
        margin = (
            values["actual_revenue"]
            - values["actual_cost"]
            + values["contract_revenue"]
            - values["contract_cost"]
            + values["estimate_revenue"]
            - values["estimate_cost"]
        )
        before = previous.get(center)
        centers.append(
            {
                "id": center,
                "name": names.get(center, "?"),
                "actual_margin": cents(values["actual_revenue"] - values["actual_cost"]),
                "contracts_margin": cents(values["contract_revenue"] - values["contract_cost"]),
                "estimate_margin": cents(values["estimate_revenue"] - values["estimate_cost"]),
                "forecast_revenue": cents(
                    values["actual_revenue"]
                    + values["contract_revenue"]
                    + values["estimate_revenue"]
                ),
                "forecast_margin": cents(margin),
                "previous_margin": cents(before[0] - before[1]) if before else None,
            }
        )
    centers.sort(key=lambda c: c["forecast_margin"], reverse=True)

    def money(bucket: dict) -> dict:
        return {
            "revenue": cents(bucket["revenue"]),
            "cost": cents(bucket["cost"]),
            "margin": cents(bucket["revenue"] - bucket["cost"]),
            "count": bucket["count"],
        }

    return {
        "year": year,
        "today": today,
        "actual": {
            "revenue": cents(actual_revenue),
            "cost": cents(actual_cost),
            "margin": cents(actual_margin),
            # Of which for the months still to come: invoiced in advance.
            "advance_margin": cents(actual_margin - to_date_margin),
        },
        "contracts": money(signed),
        "pending": money(pending),
        "estimate": money(estimate),
        # Expected sales - expected purchases = expected margin.
        "forecast_revenue": cents(forecast_revenue),
        "forecast_cost": cents(forecast_cost),
        "forecast_margin": cents(forecast),
        "fixed_costs": cents(year_fixed),
        "previous_fixed_costs": cents(previous_fixed),
        "net_profit": cents(forecast - year_fixed),
        "previous_margin": cents(previous_margin),
        "previous_net_profit": cents(previous_margin - previous_fixed),
        # The year and the two before it (comparison and chart) never imported
        # from FIC.
        "missing_years": missing_years(db, {year, year - 1, year - 2}, today),
        "months": [
            {
                "month": month,
                "margin": cents(comp.month_margin(year, month)),
                "previous_margin": cents(comp.month_margin(year - 1, month)),
                "before_previous_margin": cents(comp.month_margin(year - 2, month)),
                "future": date(year, month, 1) > today,
            }
            for month in range(1, 13)
        ],
        "centers": centers,
        "christmas": christmas(db, year, center_id),
    }


def christmas_amounts(contract: Contract) -> tuple[Decimal, Decimal]:
    """(cost, sale) of the Christmas part of a contract: all of it for spots
    and markets, only the Christmas periods for a fixed position that has them.
    """
    periods = contract.periods
    if contract.kind == ContractKind.FISSO and any(p.is_christmas for p in periods):
        periods = [p for p in periods if p.is_christmas]
    cost, sale = ZERO, ZERO
    for period in periods:
        period_cost, period_sale = period_amounts(period)
        cost += period_cost
        sale += period_sale
    return cost, sale


def christmas(db: Session, year: int, center_id: int | None = None) -> dict:
    """The Christmas markets of the season: from November of Y to January of
    Y+1.

    Expected: contracts with Christmas periods (or of market type) that touch
    the season, signed and under negotiation. For a spot or market the whole
    contract counts; for a yearly fixed position ONLY the Christmas periods,
    not the whole year, so the expected figure can be compared with the
    Christmas lines of the invoices. The extra is the one from the forecasting
    spreadsheet (calc.contract_totals): for fixed positions the Christmas price
    minus the normal one, for spots and markets the whole margin. Comparison:
    the Christmas lines of the previous season's invoices.
    """
    season_start, season_end = date(year, 11, 1), date(year + 1, 1, 31)
    names = dict(db.execute(select(ShoppingCenter.id, ShoppingCenter.name)).all())
    found = db.scalars(
        select(Contract).where(
            Contract.status != ContractStatus.ANNULLATO,
            Contract.start_date <= season_end,
            Contract.end_date >= season_start,
            *([Contract.shopping_center_id == center_id] if center_id else []),
        )
    ).all()
    per_center: dict[int, dict] = defaultdict(
        lambda: {"signed": 0, "pending": 0, "revenue": ZERO, "cost": ZERO, "extra": ZERO}
    )
    for contract in found:
        is_market = any(p.is_christmas for p in contract.periods) or is_christmas_period(
            contract.start_date, contract.end_date
        )
        if not is_market:
            continue
        totals = contract_totals(contract)
        cost, sale = christmas_amounts(contract)
        row = per_center[contract.shopping_center_id]
        row["signed" if contract.status == ContractStatus.FIRMATO else "pending"] += 1
        row["revenue"] += sale
        row["cost"] += cost
        row["extra"] += totals.christmas_extra

    def invoiced(season: int) -> dict[int, Decimal]:
        start, end = date(season, 10, 1), date(season + 1, 1, 31)
        margins: dict[int, Decimal] = defaultdict(Decimal)
        for center, amount, direction in db.execute(
            select(LineAllocation.shopping_center_id, LineAllocation.amount, Document.direction)
            .join(DocumentLine, LineAllocation.document_line_id == DocumentLine.id)
            .join(Document, DocumentLine.document_id == Document.id)
            .where(
                DocumentLine.christmas.is_(True),
                Document.document_date.between(start, end),
                # Overheads belong to no center: they do not count here.
                LineAllocation.shopping_center_id.is_not(None),
                *([LineAllocation.shopping_center_id == center_id] if center_id else []),
            )
        ).all():
            margins[center] += amount if direction == Direction.ISSUED else -amount
        return margins

    current = invoiced(year)
    previous = invoiced(year - 1)
    centers = []
    for center in sorted(
        set(per_center) | set(current) | set(previous), key=lambda c: names.get(c, "")
    ):
        row = per_center.get(
            center, {"signed": 0, "pending": 0, "revenue": ZERO, "cost": ZERO, "extra": ZERO}
        )
        has_contracts = row["signed"] + row["pending"] > 0
        invoiced_now = current.get(center, ZERO)
        centers.append(
            {
                "id": center,
                "name": names.get(center, "?"),
                "signed": row["signed"],
                "pending": row["pending"],
                "revenue": cents(row["revenue"]),
                "cost": cents(row["cost"]),
                "margin": cents(row["revenue"] - row["cost"]),
                "extra": cents(row["extra"]),
                "invoiced_margin": cents(invoiced_now),
                "previous_margin": cents(previous[center]) if center in previous else None,
                # The center forecast: contracts when there are any, otherwise
                # what this season's invoices say so far.
                "forecast_margin": cents(
                    row["revenue"] - row["cost"] if has_contracts else invoiced_now
                ),
                "source": "contratti" if has_contracts else "fatture",
            }
        )
    centers.sort(key=lambda c: c["forecast_margin"], reverse=True)
    return {
        "season": f"{year}/{str(year + 1)[2:]}",
        "start": season_start,
        "end": season_end,
        "centers": centers,
        "margin": cents(sum((c["margin"] for c in centers), ZERO)),
        "forecast_margin": cents(sum((c["forecast_margin"] for c in centers), ZERO)),
        "extra": cents(sum((c["extra"] for c in centers), ZERO)),
        "invoiced_margin": cents(sum((c["invoiced_margin"] for c in centers), ZERO)),
        "previous_margin": cents(sum((c["previous_margin"] or ZERO for c in centers), ZERO)),
        "signed": sum(c["signed"] for c in centers),
        "pending": sum(c["pending"] for c in centers),
    }
