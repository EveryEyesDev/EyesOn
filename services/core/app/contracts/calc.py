"""The forecasting spreadsheet calculations, one by one (ADR-0024).

For each position:
    cost   = weeks x weekly purchase price   (or the lump sum)
    sale   = weeks x weekly sale price       (or the lump sum)
    profit = sale - cost
    Christmas extra:
        - fixed positions: Christmas weeks x (Christmas price - base price),
          that is how much more Christmas earns compared to the normal price;
        - spots and markets: the whole profit, since they only exist for
          that period.
These are the cost, sale, profit and Christmas extra columns of the spreadsheet
the business used before, and of its summary sheet.
"""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from app.contracts.models import Contract, ContractKind, ContractPeriod, Pricing

ZERO = Decimal("0")
CENT = Decimal("0.01")
FULL_YEAR_WEEKS = Decimal("52")


@dataclass
class Totals:
    weeks: Decimal = ZERO
    cost: Decimal = ZERO
    sale: Decimal = ZERO
    margin: Decimal = ZERO
    christmas_extra: Decimal = ZERO

    def add(self, other: "Totals") -> None:
        self.weeks += other.weeks
        self.cost += other.cost
        self.sale += other.sale
        self.margin += other.margin
        self.christmas_extra += other.christmas_extra


def period_amounts(period: ContractPeriod) -> tuple[Decimal, Decimal]:
    """(cost, sale) of a period."""
    if period.pricing == Pricing.A_CORPO:
        return period.purchase_price, period.sale_price
    return period.weeks * period.purchase_price, period.weeks * period.sale_price


def contract_totals(contract: Contract) -> Totals:
    totals = Totals()
    for period in contract.periods:
        cost, sale = period_amounts(period)
        totals.weeks += period.weeks
        totals.cost += cost
        totals.sale += sale
    totals.margin = totals.sale - totals.cost

    if contract.kind == ContractKind.FISSO:
        base = _base_weekly_sale(contract)
        if base is not None:
            for period in contract.periods:
                if period.is_christmas and period.pricing == Pricing.SETTIMANALE:
                    totals.christmas_extra += period.weeks * (period.sale_price - base)
    else:
        totals.christmas_extra = totals.margin

    for field in ("cost", "sale", "margin", "christmas_extra"):
        setattr(totals, field, getattr(totals, field).quantize(CENT))
    return totals


def scaled(totals: Totals, factor: Decimal) -> Totals:
    """The same totals for a part of the contract (e.g. the share of the year)."""
    return Totals(
        weeks=(totals.weeks * factor).quantize(CENT),
        cost=(totals.cost * factor).quantize(CENT),
        sale=(totals.sale * factor).quantize(CENT),
        margin=(totals.margin * factor).quantize(CENT),
        christmas_extra=(totals.christmas_extra * factor).quantize(CENT),
    )


def is_temporary(contract: Contract) -> bool:
    """Spot or market: contract under a year or not of the fixed type."""
    return contract.kind != ContractKind.FISSO or contract_totals(contract).weeks < FULL_YEAR_WEEKS


def overlap_days(start: date, end: date, window_start: date, window_end: date) -> int:
    """How many days of [start, end] fall in [window_start, window_end]."""
    first = max(start, window_start)
    last = min(end, window_end)
    return max((last - first).days + 1, 0)


def share_between(contract: Contract, start: date, end: date) -> Decimal:
    """Which part of the contract falls between start and end (0 to 1), in
    days.

    A contract across two years (a market from 14/11 to 11/01, a yearly one
    from June to June) must be split between the years, not counted whole in
    each.
    """
    total_days = (contract.end_date - contract.start_date).days + 1
    if total_days <= 0:
        return ZERO
    return Decimal(overlap_days(contract.start_date, contract.end_date, start, end)) / Decimal(
        total_days
    )


def year_share(contract: Contract, year: int) -> Decimal:
    return share_between(contract, date(year, 1, 1), date(year, 12, 31))


def _base_weekly_sale(contract: Contract) -> Decimal | None:
    # The "normal" price: the one of the first weekly, non-Christmas period.
    for period in contract.periods:
        if not period.is_christmas and period.pricing == Pricing.SETTIMANALE:
            return period.sale_price
    return None
