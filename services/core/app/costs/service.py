"""When fixed costs fall and how much they add up to in a year (ADR-0022).

A recurring cost falls on its start day and then every N months (N from the
frequency), up to and including the end date. If the day does not exist in the
month (the 31st in a 30-day month), it falls on the last day of the month.
"""

import calendar
from collections.abc import Iterable, Iterator
from datetime import date
from decimal import Decimal

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.costs.models import MONTHS, CostKind, FixedCost

ZERO = Decimal("0")


def _add_months(start: date, months: int) -> date:
    month = start.month - 1 + months
    year = start.year + month // 12
    month = month % 12 + 1
    day = min(start.day, calendar.monthrange(year, month)[1])
    return date(year, month, day)


def occurrences(cost: FixedCost, start: date, end: date) -> Iterator[date]:
    """The dates the cost falls on between start and end (inclusive)."""
    if cost.kind == CostKind.OCCASIONALE or cost.frequency is None:
        if start <= cost.start_date <= end:
            yield cost.start_date
        return
    step = MONTHS[cost.frequency]
    last = min(cost.end_date, end) if cost.end_date else end
    index = 0
    when = cost.start_date
    while when <= last:
        if when >= start:
            yield when
        index += 1
        when = _add_months(cost.start_date, index * step)


def costs_between(db: Session, start: date, end: date) -> list[FixedCost]:
    """The costs that may fall between start and end."""
    return list(
        db.scalars(
            select(FixedCost)
            .where(
                FixedCost.start_date <= end,
                or_(FixedCost.end_date.is_(None), FixedCost.end_date >= start),
            )
            .order_by(FixedCost.start_date, FixedCost.id)
        ).all()
    )


def by_month(db: Session, start: date, end: date) -> dict[date, Decimal]:
    """How much falls in each month between start and end (key: the 1st of the
    month). Used by the monthly margin.
    """
    result: dict[date, Decimal] = {}
    for cost in costs_between(db, start, end):
        for when in occurrences(cost, start, end):
            month = when.replace(day=1)
            result[month] = result.get(month, ZERO) + cost.amount
    return result


def monthly(costs: Iterable[FixedCost], year: int) -> list[Decimal]:
    """The total of each month of the year (12 amounts)."""
    months = [ZERO] * 12
    for cost in costs:
        for when in occurrences(cost, date(year, 1, 1), date(year, 12, 31)):
            months[when.month - 1] += cost.amount
    return months


def year_total(db: Session, year: int) -> Decimal:
    return sum(monthly(costs_between(db, date(year, 1, 1), date(year, 12, 31)), year), ZERO)


def cost_in_year(cost: FixedCost, year: int) -> Decimal:
    count = sum(1 for _ in occurrences(cost, date(year, 1, 1), date(year, 12, 31)))
    return cost.amount * count


def next_date(cost: FixedCost, today: date) -> date | None:
    """The next time the cost falls, from today onwards."""
    horizon = _add_months(today, 13)
    return next(occurrences(cost, today, horizon), None)
