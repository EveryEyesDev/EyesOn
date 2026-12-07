"""What to notify and to whom (ADR-0012).

Every user picks on the Notifications page which types to receive
(app/notifications/kinds.py); all of them are on by default.

Every morning the "send-notifications" command (app/cli.py, server timer) sends
to whoever has them on:
- reminders for today or overdue, their own or shared (ADR-0026);
- spots and markets ending within SPOT_NOTICE_DAYS days;
- to admin and accounting: overdue unpaid proformas and the year's invoices
  still to assign to a center. No news, no notification.

The other types go out immediately, when the thing happens (notify): contract
signed, proforma paid, end of a FIC import, new login.
"""

import json
import logging
from collections.abc import Callable, Iterable
from dataclasses import asdict, dataclass
from datetime import date, timedelta

import httpx2
from sqlalchemy import exists, extract, func, or_, select
from sqlalchemy.orm import Session

from app.attribution.models import LineAllocation
from app.auth.models import User
from app.config import get_settings
from app.contracts.calc import is_temporary
from app.contracts.models import Contract, ContractStatus
from app.fic.models import Document, DocumentLine
from app.notifications import push
from app.notifications.kinds import BY_KEY
from app.notifications.models import NotificationPreference, PushSubscription
from app.proforma.models import Proforma, ProformaStatus
from app.reminders.models import Reminder

logger = logging.getLogger(__name__)

# The push service answers like this when the browser revoked the permission or
# the subscription expired: the subscription is useless and gets deleted.
GONE = {404, 410}


@dataclass
class Message:
    title: str
    body: str
    # The page that opens when the notification is tapped.
    url: str


# The client for immediate notifications: tests replace it with a fake push
# service (like get_push_http in the routes).
EVENT_HTTP: Callable[[], httpx2.Client] = httpx2.Client


def wants(db: Session, user: User, kind: str) -> bool:
    """The user can receive this type (role) and did not turn it off."""
    if user.role not in BY_KEY[kind].roles:
        return False
    choice = db.get(NotificationPreference, (user.id, kind))
    return choice is None or choice.enabled


@dataclass
class Report:
    sent: int = 0
    removed: int = 0
    failed: int = 0


def messages_for(db: Session, user: User, today: date) -> list[Message]:
    messages = []
    if wants(db, user, "promemoria"):
        messages += _reminders(db, user, today)
    if wants(db, user, "spot_scadenza"):
        messages += _expiring_spots(db, today)
    if wants(db, user, "proforma_scaduti"):
        messages += _overdue_proformas(db, today)
    if wants(db, user, "documenti_da_associare"):
        messages += _unassigned(db, today)
    return messages


def _reminders(db: Session, user: User, today: date) -> list[Message]:
    """Reminders not done for today or overdue, the user's own or shared (ADR-0026)."""
    due = db.scalars(
        select(Reminder)
        .where(
            Reminder.done.is_(False),
            Reminder.due_date <= today,
            or_(Reminder.assigned_to_id.is_(None), Reminder.assigned_to_id == user.id),
        )
        .order_by(Reminder.important.desc(), Reminder.due_date, Reminder.due_time)
    ).all()
    if not due:
        return []
    others = f" e altri {len(due) - 1}" if len(due) > 1 else ""
    late = sum(1 for r in due if r.due_date < today)
    tail = f" ({late} in ritardo)" if late else ""
    return [
        Message(
            title="Promemoria di oggi",
            body=f"{due[0].title}{others}{tail}.",
            url="/promemoria",
        )
    ]


def _expiring_spots(db: Session, today: date) -> list[Message]:
    messages = []
    notice = today + timedelta(days=get_settings().spot_notice_days)
    expiring = [
        contract
        for contract in db.scalars(
            select(Contract)
            .where(
                Contract.status != ContractStatus.ANNULLATO,
                Contract.end_date >= today,
                Contract.end_date <= notice,
            )
            .order_by(Contract.end_date)
        ).all()
        if is_temporary(contract)
    ]
    if expiring:
        first = expiring[0]
        when = {0: "oggi", 1: "domani"}.get(
            (first.end_date - today).days, f"tra {(first.end_date - today).days} giorni"
        )
        others = f" e altri {len(expiring) - 1}" if len(expiring) > 1 else ""
        messages.append(
            Message(
                title="Spot in scadenza",
                body=f"{first.operator_name} ({first.shopping_center.name}) scade {when}{others}.",
                url="/spot",
            )
        )

    return messages


def _overdue_proformas(db: Session, today: date) -> list[Message]:
    count, total = db.execute(
        select(func.count(Proforma.id), func.sum(Proforma.amount_gross)).where(
            Proforma.status == ProformaStatus.EMESSO, Proforma.due_date < today
        )
    ).one()
    if not count:
        return []
    euro = f"{total:,.2f}".replace(",", " ").replace(".", ",").replace(" ", ".")
    one = "proforma scaduto e non pagato" if count == 1 else "proforma scaduti e non pagati"
    return [
        Message(
            title="Proforma scaduti", body=f"{count} {one}, in tutto {euro} €.", url="/proforma"
        )
    ]


def _unassigned(db: Session, today: date) -> list[Message]:
    attributed = exists().where(
        LineAllocation.document_line_id == DocumentLine.id,
        DocumentLine.document_id == Document.id,
    )
    unassigned = db.scalar(
        select(func.count(Document.id)).where(
            extract("year", Document.document_date) == today.year, ~attributed
        )
    )
    if not unassigned:
        return []
    return [
        Message(
            title="Documenti da associare",
            body=f"{unassigned} fatture del {today.year} non sono attribuite a un centro.",
            url="/attribuzione",
        )
    ]


def deliver(
    db: Session, http: httpx2.Client, subscription: PushSubscription, message: Message
) -> Report:
    """Send a message to a browser. Expired subscriptions are deleted."""
    settings = get_settings()
    if not settings.vapid_private_key:
        raise RuntimeError("Notifiche push non configurate")
    try:
        status = push.send(
            http,
            subscription.endpoint,
            subscription.p256dh,
            subscription.auth,
            json.dumps(asdict(message)).encode(),
            settings.vapid_private_key.get_secret_value(),
            settings.vapid_subject,
        )
    except (httpx2.HTTPError, ValueError) as error:
        logger.warning("Notification not sent: %s", type(error).__name__)
        return Report(failed=1)
    if status in GONE:
        db.delete(subscription)
        return Report(removed=1)
    if status >= 400:
        logger.warning("Push service answered %s", status)
        return Report(failed=1)
    return Report(sent=1)


def send_daily(db: Session, http: httpx2.Client, today: date) -> Report:
    total = Report()
    users = db.scalars(
        select(User).where(User.is_active, exists().where(PushSubscription.user_id == User.id))
    ).all()
    for user in users:
        messages = messages_for(db, user, today)
        subscriptions = db.scalars(
            select(PushSubscription).where(PushSubscription.user_id == user.id)
        ).all()
        for subscription in subscriptions:
            for message in messages:
                result = deliver(db, http, subscription, message)
                total.sent += result.sent
                total.failed += result.failed
                total.removed += result.removed
                if result.removed:
                    break
    db.commit()
    return total


def notify(
    db: Session,
    kind: str,
    message: Message,
    users: Iterable[User] | None = None,
    *,
    exclude: User | None = None,
) -> Report:
    """Send a message of an "immediately" type right away.

    Without users: to every active user who can receive it. Whoever did the
    thing (exclude) does not get notified about what they just did. It never
    makes the caller fail: without VAPID keys, without devices or with the push
    service down, nothing is sent and that is it. Call it after committing what
    is being notified.
    """
    report = Report()
    if not get_settings().push_configured:
        return report
    try:
        if users is None:
            users = db.scalars(select(User).where(User.is_active)).all()
        targets = [u for u in users if u.is_active and u != exclude and wants(db, u, kind)]
        subscriptions = [
            sub
            for u in targets
            for sub in db.scalars(
                select(PushSubscription).where(PushSubscription.user_id == u.id)
            ).all()
        ]
        if not subscriptions:
            return report
        with EVENT_HTTP() as http:
            for subscription in subscriptions:
                result = deliver(db, http, subscription, message)
                report.sent += result.sent
                report.failed += result.failed
                report.removed += result.removed
        db.commit()
    except Exception:
        # A failed notification must not break the signature, payment or login
        # that triggered it (already saved).
        logger.exception("Notification %s not sent", kind)
        db.rollback()
    return report
