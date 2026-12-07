"""Outgoing bank movements matched to fixed costs (ADR-0009).

Two cases, picked by hand by whoever does the matching:

- **New one-off cost**: transfer fees, stamp duty, card charges... The movement
  creates a one-off cost with the same amount and date, already matched.
  Unlinking the movement makes the cost disappear: a cost born from a movement
  never outlives it.
- **Installment of an existing fixed cost**: the November salary pays the
  November installment of the recurring cost "Salary" (or a one-off cost typed
  in earlier). Nothing new is created: the cost was already there.

No duplicates: a movement pays a single thing, an installment cannot be paid
beyond its amount, and nothing is created from a movement that is already
matched.
"""

from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.bank.models import BankMovement
from app.costs import service as costs
from app.costs.models import CostCategory, CostKind, FixedCost
from app.proforma.service import ProformaError

ZERO = Decimal("0")
# Installments a movement can pay: from six weeks before to two weeks after (a
# salary is often paid at the start of the next month).
BEFORE = timedelta(days=45)
AFTER = timedelta(days=15)


def paid_by_date(db: Session, cost_ids: list[int]) -> dict[tuple[int, date], Decimal]:
    """How much of each installment (cost, day) has already been paid through the bank."""
    if not cost_ids:
        return {}
    rows = db.execute(
        select(BankMovement.fixed_cost_id, BankMovement.cost_date, func.sum(BankMovement.amount))
        .where(BankMovement.fixed_cost_id.in_(cost_ids))
        .group_by(BankMovement.fixed_cost_id, BankMovement.cost_date)
    ).all()
    # Outgoing movements are negative on the bank statement.
    return {(cost_id, when): -total for cost_id, when, total in rows}


def installments(db: Session, start: date, end: date) -> list[tuple[FixedCost, date, Decimal]]:
    """Installments between start and end with what is left to pay: (cost, day,
    left). Costs born from a movement are already paid and do not show up.
    """
    found = [c for c in costs.costs_between(db, start, end) if not c.from_bank]
    paid = paid_by_date(db, [c.id for c in found])
    result = []
    for cost in found:
        for when in costs.occurrences(cost, start, end):
            left = cost.amount - paid.get((cost.id, when), ZERO)
            if left > 0:
                result.append((cost, when, left))
    return result


def _check(movement: BankMovement) -> None:
    if movement.amount >= 0:
        raise ProformaError("Ai costi fissi si abbinano solo le uscite")
    if movement.matched:
        raise ProformaError("Il movimento è già abbinato")


def link(db: Session, movement: BankMovement, cost_id: int, when: date, method: str) -> None:
    """The movement pays the `when` installment of the cost (even just part of it)."""
    _check(movement)
    cost = db.get(FixedCost, cost_id)
    if cost is None or cost.from_bank:
        raise ProformaError("Costo fisso non trovato")
    if when not in list(costs.occurrences(cost, when, when)):
        raise ProformaError("Il costo non ha una rata in quel giorno")
    left = cost.amount - paid_by_date(db, [cost.id]).get((cost.id, when), ZERO)
    if -movement.amount > left:
        raise ProformaError("Il movimento supera quanto resta di questa rata")
    movement.fixed_cost_id = cost.id
    movement.cost_date = when
    movement.match_method = method
    db.flush()


def create_occasional(
    db: Session,
    movement: BankMovement,
    *,
    description: str,
    category_id: int | None,
    category_name: str | None,
) -> FixedCost:
    """Create the one-off cost of the movement and match it."""
    _check(movement)
    category = _category(db, category_id, category_name)
    cost = FixedCost(
        description=" ".join(description.split())[:200] or "Spesa bancaria",
        category=category,
        amount=-movement.amount,
        kind=CostKind.OCCASIONALE,
        frequency=None,
        start_date=movement.booking_date,
        end_date=None,
        notes=f"Dall'estratto conto del {movement.booking_date:%d/%m/%Y}: {movement.description}"[
            :2000
        ],
        from_bank=True,
    )
    db.add(cost)
    db.flush()
    movement.fixed_cost_id = cost.id
    movement.cost_date = cost.start_date
    movement.match_method = "manuale"
    db.flush()
    return cost


def unlink(db: Session, movement: BankMovement) -> None:
    cost = movement.fixed_cost
    movement.fixed_cost_id = None
    movement.cost_date = None
    movement.match_method = None
    db.flush()
    if cost is not None and cost.from_bank:
        db.delete(cost)
        db.flush()


def _category(db: Session, category_id: int | None, name: str | None) -> CostCategory:
    if category_id is not None:
        category = db.get(CostCategory, category_id)
        if category is None:
            raise ProformaError("Categoria non trovata")
        return category
    clean = " ".join((name or "").split())[:80]
    if not clean:
        raise ProformaError("Scegli o scrivi la categoria")
    existing = db.scalar(select(CostCategory).where(func.lower(CostCategory.name) == clean.lower()))
    if existing:
        return existing
    category = CostCategory(name=clean)
    db.add(category)
    db.flush()
    return category
