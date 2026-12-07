"""Reminders and calendar API (ADR-0026). For every role: it is the staff's shared to-do list."""

from datetime import date, time
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import case, select

from app import audit
from app.auth import security
from app.auth.dependencies import Db, require_role
from app.auth.models import Role, User
from app.auth.sessions import client_ip
from app.reminders import calendar
from app.reminders.models import Reminder

router = APIRouter(tags=["promemoria"])

AnyUser = Annotated[User, Depends(require_role(Role.ADMIN, Role.AMMINISTRAZIONE, Role.OPERATORE))]

# At most two months at a time: a month grid plus the days around it.
MAX_DAYS = 62


class ReminderIn(BaseModel):
    title: Annotated[str, Field(min_length=1, max_length=200)]
    notes: Annotated[str | None, Field(max_length=2000)] = None
    due_date: Annotated[date | None, Field(ge=date(2000, 1, 1), le=date(2100, 12, 31))] = None
    due_time: time | None = None
    important: bool = False
    # Nobody = everyone.
    assigned_to_id: int | None = None

    @model_validator(mode="after")
    def time_needs_date(self):
        if self.due_time and not self.due_date:
            raise ValueError("L'ora va insieme a una data")
        return self


class DoneIn(BaseModel):
    done: bool


class Person(BaseModel):
    id: int
    name: str


class ReminderOut(BaseModel):
    id: int
    title: str
    notes: str | None
    due_date: date | None
    due_time: time | None
    important: bool
    done: bool
    done_at: str | None
    done_by: str | None
    created_by: str | None
    created_by_id: int | None
    assigned_to: Person | None
    # Whoever looks at it can delete it (the author or an admin).
    can_delete: bool


class EventOut(BaseModel):
    date: date
    time: time | None
    kind: str
    title: str
    detail: str
    url: str
    important: bool
    done: bool
    reminder_id: int | None


def _out(reminder: Reminder, user: User) -> ReminderOut:
    return ReminderOut(
        id=reminder.id,
        title=reminder.title,
        notes=reminder.notes,
        due_date=reminder.due_date,
        due_time=reminder.due_time,
        important=reminder.important,
        done=reminder.done,
        done_at=reminder.done_at.isoformat() if reminder.done_at else None,
        done_by=reminder.done_by.name if reminder.done_by else None,
        created_by=reminder.created_by.name if reminder.created_by else None,
        created_by_id=reminder.created_by_id,
        assigned_to=Person(id=reminder.assigned_to.id, name=reminder.assigned_to.name)
        if reminder.assigned_to
        else None,
        can_delete=user.role == Role.ADMIN or reminder.created_by_id == user.id,
    )


def _get(db: Db, reminder_id: int) -> Reminder:
    reminder = db.get(Reminder, reminder_id)
    if reminder is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Promemoria non trovato")
    return reminder


def _check_person(db: Db, user_id: int | None) -> None:
    if user_id is None:
        return
    person = db.get(User, user_id)
    if person is None or not person.is_active:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Utente non trovato")


@router.get("/reminders")
def list_reminders(
    user: AnyUser, db: Db, state: Literal["aperti", "fatti"] = "aperti"
) -> list[ReminderOut]:
    """To do: important ones first, then by date (no date at the end). Done:
    most recent first, the last 100.
    """
    query = select(Reminder).where(Reminder.done == (state == "fatti"))
    if state == "fatti":
        query = query.order_by(Reminder.done_at.desc()).limit(100)
    else:
        query = query.order_by(
            Reminder.important.desc(),
            case((Reminder.due_date.is_(None), 1), else_=0),
            Reminder.due_date,
            Reminder.due_time,
            Reminder.id,
        )
    return [_out(r, user) for r in db.scalars(query).unique().all()]


@router.get("/reminders/people")
def people(user: AnyUser, db: Db) -> list[Person]:
    """Active users a reminder can be assigned to: id and name only."""
    rows = db.scalars(select(User).where(User.is_active.is_(True)).order_by(User.name)).all()
    return [Person(id=u.id, name=u.name) for u in rows]


@router.post("/reminders", status_code=status.HTTP_201_CREATED)
def create_reminder(body: ReminderIn, user: AnyUser, request: Request, db: Db) -> ReminderOut:
    _check_person(db, body.assigned_to_id)
    reminder = Reminder(
        title=body.title.strip(),
        notes=(body.notes or "").strip() or None,
        due_date=body.due_date,
        due_time=body.due_time,
        important=body.important,
        assigned_to_id=body.assigned_to_id,
        created_by_id=user.id,
    )
    db.add(reminder)
    db.flush()
    audit.record(db, "reminder_created", user=user, ip=client_ip(request), reminder=reminder.id)
    db.commit()
    db.refresh(reminder)
    return _out(reminder, user)


@router.put("/reminders/{reminder_id}")
def update_reminder(
    reminder_id: int, body: ReminderIn, user: AnyUser, request: Request, db: Db
) -> ReminderOut:
    reminder = _get(db, reminder_id)
    _check_person(db, body.assigned_to_id)
    reminder.title = body.title.strip()
    reminder.notes = (body.notes or "").strip() or None
    reminder.due_date = body.due_date
    reminder.due_time = body.due_time
    reminder.important = body.important
    reminder.assigned_to_id = body.assigned_to_id
    audit.record(db, "reminder_updated", user=user, ip=client_ip(request), reminder=reminder.id)
    db.commit()
    db.refresh(reminder)
    return _out(reminder, user)


@router.post("/reminders/{reminder_id}/done")
def set_done(reminder_id: int, body: DoneIn, user: AnyUser, db: Db) -> ReminderOut:
    """Tick (or untick). It does not go into the audit log: it is everyday
    work, and who did it stays written on the reminder.
    """
    reminder = _get(db, reminder_id)
    reminder.done = body.done
    reminder.done_at = security.utc_now() if body.done else None
    reminder.done_by_id = user.id if body.done else None
    db.commit()
    db.refresh(reminder)
    return _out(reminder, user)


@router.delete("/reminders/{reminder_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_reminder(reminder_id: int, user: AnyUser, request: Request, db: Db) -> None:
    reminder = _get(db, reminder_id)
    if user.role != Role.ADMIN and reminder.created_by_id != user.id:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, "Solo chi l'ha scritto o un admin può cancellarlo"
        )
    title = reminder.title
    db.delete(reminder)
    audit.record(db, "reminder_deleted", user=user, ip=client_ip(request), title=title)
    db.commit()


@router.get("/calendar")
def get_calendar(
    user: AnyUser,
    db: Db,
    start: Annotated[date, Query()],
    end: Annotated[date, Query()],
) -> list[EventOut]:
    """Events between start and end (inclusive), at most 62 days."""
    if end < start or (end - start).days > MAX_DAYS:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Intervallo di date non valido")
    return [EventOut(**vars(e)) for e in calendar.events(db, user, start, end)]
