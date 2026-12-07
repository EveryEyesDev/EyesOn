"""The calendar (ADR-0026): reminders with a date and the due dates the app
already knows about, without having to type them.

- reminder: the staff's reminders with a date (every role);
- spot: the end of spots and markets (every role, like the Spot section);
- contract: start and end of fixed contracts (admin and accounting);
- proforma: due date of proformas issued and not paid yet (admin and
  accounting);
- cost: fixed cost installments (admin and accounting).

Cancelled contracts do not show up.
"""

import datetime as dt
from dataclasses import dataclass
from datetime import date

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.auth.models import Role, User
from app.contracts.calc import is_temporary
from app.contracts.models import Contract, ContractStatus
from app.costs import service as costs
from app.proforma.models import Proforma, ProformaStatus
from app.reminders.models import Reminder

STAFF = (Role.ADMIN, Role.AMMINISTRAZIONE)


@dataclass
class Event:
    date: dt.date
    kind: str
    title: str
    detail: str
    url: str
    important: bool = False
    done: bool = False
    time: dt.time | None = None
    reminder_id: int | None = None


def _euro(amount) -> str:
    return f"{amount:,.2f}".replace(",", " ").replace(".", ",").replace(" ", ".") + " €"


def events(db: Session, user: User, start: date, end: date) -> list[Event]:
    found: list[Event] = []
    staff = user.role in STAFF

    for reminder in db.scalars(
        select(Reminder).where(Reminder.due_date >= start, Reminder.due_date <= end)
    ).all():
        who = reminder.assigned_to.name if reminder.assigned_to else "tutti"
        found.append(
            Event(
                date=reminder.due_date,
                time=reminder.due_time,
                kind="promemoria",
                title=reminder.title,
                detail=f"Per {who}",
                url="/promemoria",
                important=reminder.important,
                done=reminder.done,
                reminder_id=reminder.id,
            )
        )

    contracts = db.scalars(
        select(Contract).where(
            Contract.status != ContractStatus.ANNULLATO,
            or_(
                Contract.end_date.between(start, end),
                Contract.start_date.between(start, end),
            ),
        )
    ).all()
    for contract in contracts:
        place = f"{contract.operator_name} · {contract.shopping_center.name}"
        if is_temporary(contract):
            if start <= contract.end_date <= end:
                found.append(Event(contract.end_date, "spot", "Fine spot", place, "/spot"))
            continue
        if not staff:
            continue
        url = f"/contratti/{contract.id}"
        if start <= contract.start_date <= end:
            found.append(Event(contract.start_date, "contratto", "Inizio contratto", place, url))
        if start <= contract.end_date <= end:
            found.append(
                Event(contract.end_date, "contratto", "Fine contratto", place, url, important=True)
            )

    if staff:
        for proforma in db.scalars(
            select(Proforma).where(
                Proforma.status == ProformaStatus.EMESSO,
                Proforma.due_date.between(start, end),
            )
        ).all():
            number = proforma.fic_number or f"#{proforma.id}"
            found.append(
                Event(
                    proforma.due_date,
                    "proforma",
                    f"Scade il proforma {number}",
                    f"{proforma.contract.operator_name} · {_euro(proforma.amount_gross)}",
                    "/proforma",
                    important=proforma.due_date < date.today(),
                )
            )
        for cost in costs.costs_between(db, start, end):
            for when in costs.occurrences(cost, start, end):
                found.append(
                    Event(
                        when,
                        "costo",
                        cost.description,
                        f"{cost.category.name} · {_euro(cost.amount)}",
                        f"/costi-fissi?anno={when.year}",
                    )
                )

    # By day first, then the important ones, then by time (no time at the end).
    found.sort(key=lambda e: (e.date, not e.important, e.time or dt.time.max, e.title.lower()))
    return found
