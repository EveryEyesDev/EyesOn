"""Payment reminders (ADR-0011).

Invoices and proformas to collect that are overdue, even by a single day, show
up on the Solleciti page. The staff picks a template, checks the preview
(recipient, subject, body: all editable) and sends with one click.

Automatic dunning is turned on from the page: every morning the server sends
the first reminder after N days overdue and the second M days after the first,
only to operators with an email, never more than two. A reminder to someone who
just paid, with the transfer not yet on the bank statement, would do damage: if
the uploaded statement is more than a week old, automatic sending stays paused.
"""

import html
import re
import uuid
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import audit
from app.auth.security import utc_now
from app.bank import outstanding
from app.bank.models import BankMovement
from app.contracts.models import Contract
from app.dunning.models import DunningEmail, DunningSettings, DunningTemplate
from app.dunning.resend import ResendClient, ResendError
from app.fic.models import Counterparty

PLACEHOLDER = re.compile(r"\{(\w+)\}")
KIND_LABELS = {"fattura": "fattura", "proforma": "proforma", "spesa": "spesa"}
# The server sends at most two reminders per document on its own (the first and
# the second template); after that, only by hand.
MAX_AUTO_STEPS = 2
# After this many days without new movements the bank statement is "old" and
# automatic sending stops.
STALE_BANK_DAYS = 7


class DunningError(Exception):
    """Error meant for the user."""


@dataclass
class Overdue:
    item: outstanding.Item
    email: str | None
    sent_count: int
    last_sent: datetime | None


def overdue_items(db: Session, today: date | None = None) -> list[Overdue]:
    """Overdue receivables, oldest first, with the suggested email and how many
    reminders were already sent.
    """
    today = today or date.today()
    since = outstanding.coverage_start(db) or date(today.year, 1, 1)
    items = [i for i in outstanding.open_items(db, "in", since) if (i.due_date or i.date) < today]
    sent = {
        key: (count, last)
        for key, count, last in db.execute(
            select(DunningEmail.item_key, func.count(), func.max(DunningEmail.sent_at)).group_by(
                DunningEmail.item_key
            )
        ).all()
    }
    emails = suggested_emails(db, items)
    return [
        Overdue(i, emails.get(i.key), *sent.get(i.key, (0, None)))  # type: ignore[arg-type]
        for i in items
    ]


def suggested_emails(db: Session, items: list[outstanding.Item]) -> dict[str, str]:
    """The email to send the reminder to, in order: the one chosen in the app
    for the operator, the one on their contract, the one on FIC.
    """
    party_ids = {i.counterparty_id for i in items if i.counterparty_id}
    parties = {
        p.id: p for p in db.scalars(select(Counterparty).where(Counterparty.id.in_(party_ids)))
    }
    # The operator's most recent contract with an email.
    from_contracts: dict[int, str] = {}
    for client_id, email in db.execute(
        select(Contract.client_id, Contract.operator_email)
        .where(Contract.client_id.in_(party_ids), Contract.operator_email.is_not(None))
        .order_by(Contract.start_date)
    ).all():
        from_contracts[client_id] = email
    found: dict[str, str] = {}
    for item in items:
        party = parties.get(item.counterparty_id or 0)
        contract_email = item.proforma.contract.operator_email if item.proforma else None
        email = (
            (party.dunning_email if party else None)
            or contract_email
            or from_contracts.get(item.counterparty_id or 0)
            or (party.email if party else None)
        )
        if email:
            found[item.key] = email
    return found


def find_item(db: Session, key: str) -> outstanding.Item:
    since = outstanding.coverage_start(db) or date(date.today().year, 1, 1)
    item = next((i for i in outstanding.open_items(db, "in", since) if i.key == key), None)
    if item is None:
        raise DunningError("Documento non trovato tra quelli da incassare")
    return item


def document_label(item: outstanding.Item) -> str:
    number = f" n. {item.number}" if item.number else ""
    return f"{KIND_LABELS[item.kind]}{number} del {item.date:%d/%m/%Y}"


def euro(amount) -> str:  # noqa: ANN001
    text = f"{amount:,.2f}".replace(",", " ").replace(".", ",").replace(" ", ".")
    return f"{text} €"


def values(item: outstanding.Item, today: date | None = None) -> dict[str, str]:
    today = today or date.today()
    due = item.due_date or item.date
    return {
        "operatore": item.counterparty,
        "documento": document_label(item),
        "numero": item.number or "",
        "data": f"{item.date:%d/%m/%Y}",
        "scadenza": f"{due:%d/%m/%Y}",
        "giorni": str(max(0, (today - due).days)),
        "importo": euro(item.total),
        "residuo": euro(item.left),
        "centro": ", ".join(sorted(item.centers.values())),
    }


def render(text: str, data: dict[str, str]) -> str:
    """Replace the known placeholders; the others stay as they are. No
    str.format: a text written by a user with "{0.__class__}" must not be able
    to read anything from the program.
    """
    return PLACEHOLDER.sub(lambda m: data.get(m.group(1), m.group(0)), text)


def to_html(body: str) -> str:
    """The body as simple HTML: everything escaped, line breaks where there are line breaks."""
    paragraphs = [
        "<p>" + html.escape(block).replace("\n", "<br>") + "</p>"
        for block in re.split(r"\n\s*\n", body.strip())
    ]
    return (
        '<div style="font-family:Arial,sans-serif;font-size:14px;line-height:1.5;color:#111">'
        + "".join(paragraphs)
        + "</div>"
    )


def send(
    db: Session,
    client: ResendClient,
    *,
    item: outstanding.Item,
    to: str,
    subject: str,
    body: str,
    template_id: int | None,
    sender: str,
    reply_to: str | None,
    user_id: int | None,
    remember: bool,
    automatic: bool = False,
    idempotency_key: str | None = None,
) -> DunningEmail:
    # No line breaks in the subject: a subject with "\nBcc: ..." must not be
    # able to add headers to the email.
    subject = " ".join(subject.split())
    if template_id is not None and db.get(DunningTemplate, template_id) is None:
        template_id = None
    provider_id = client.send(
        sender=sender,
        to=to,
        subject=subject,
        text=body,
        html=to_html(body),
        reply_to=reply_to,
        idempotency_key=idempotency_key or f"sollecito-{uuid.uuid4()}",
    )
    record = DunningEmail(
        item_key=item.key,
        counterparty_id=item.counterparty_id,
        document_label=document_label(item),
        to_email=to,
        subject=subject,
        body=body,
        template_id=template_id,
        provider_id=provider_id or None,
        sent_by_id=user_id,
        automatic=automatic,
        sent_at=utc_now(),
    )
    db.add(record)
    if remember and item.counterparty_id:
        party = db.get(Counterparty, item.counterparty_id)
        if party is not None:
            party.dunning_email = to
    db.flush()
    return record


# --- Automatic dunning
# ---------------------------------------------------------


def dunning_settings(db: Session) -> DunningSettings:
    """The single automatic dunning row (created by the migration)."""
    row = db.get(DunningSettings, 1)
    if row is None:
        row = DunningSettings(id=1, auto_enabled=False, first_after_days=7, repeat_after_days=15)
        db.add(row)
        db.flush()
    return row


def bank_up_to(db: Session) -> date | None:
    """Up to which day the uploaded bank statement goes."""
    return db.scalar(select(func.max(BankMovement.booking_date)))


def auto_pause(db: Session, settings: DunningSettings, today: date, configured: bool) -> str | None:
    """Why automatic dunning is on but not sending, or None if it is."""
    if not settings.auto_enabled:
        return None
    if not configured:
        return "il servizio di invio email non è configurato sul server"
    up_to = bank_up_to(db)
    if up_to is None:
        return "non è ancora stato caricato nessun estratto conto"
    if (today - up_to).days > STALE_BANK_DAYS:
        return (
            f"l'estratto conto arriva al {up_to:%d/%m/%Y}: caricate quello nuovo, così non "
            "parte un sollecito a chi ha già pagato"
        )
    return None


def next_auto(item: Overdue, settings: DunningSettings, today: date) -> date | None:
    """When the next automatic reminder for this item will go out (today if it
    is already time), or None if none will: no email, or two reminders already
    sent.
    """
    if not item.email or item.sent_count >= MAX_AUTO_STEPS:
        return None
    if item.sent_count == 0 or item.last_sent is None:
        when = (item.item.due_date or item.item.date) + timedelta(days=settings.first_after_days)
    else:
        when = item.last_sent.date() + timedelta(days=settings.repeat_after_days)
    return max(when, today)


def step_templates(db: Session) -> list[DunningTemplate | None]:
    """The templates of the first and second reminder: the ones with these
    names, otherwise the first two created.
    """
    rows = list(db.scalars(select(DunningTemplate).order_by(DunningTemplate.id)))
    by_name = {t.name: t for t in rows}
    first = by_name.get("Primo sollecito") or (rows[0] if rows else None)
    second = by_name.get("Secondo sollecito") or next((t for t in rows if t is not first), first)
    return [first, second]


@dataclass
class AutoReport:
    sent: int = 0
    failed: int = 0
    without_email: int = 0
    paused: str | None = None


def send_automatic(
    db: Session,
    client: ResendClient,
    today: date,
    *,
    sender: str,
    reply_to: str | None,
    configured: bool = True,
) -> AutoReport:
    """Today's automatic reminders. Each email has a fixed idempotency key
    (item and step): if the command runs twice on the same day, Resend does not
    send two emails.
    """
    settings = dunning_settings(db)
    report = AutoReport()
    if not settings.auto_enabled:
        report.paused = "invio automatico spento"
        return report
    report.paused = auto_pause(db, settings, today, configured)
    templates = step_templates(db)
    if report.paused is None and templates[0] is None:
        report.paused = "nessun modello di sollecito"
    if report.paused:
        return report
    for overdue in overdue_items(db, today):
        if not overdue.email:
            report.without_email += 1
            continue
        if next_auto(overdue, settings, today) != today:
            continue
        step = overdue.sent_count + 1
        template = templates[step - 1] or templates[0]
        if template is None:
            break
        data = values(overdue.item, today)
        try:
            record = send(
                db,
                client,
                item=overdue.item,
                to=overdue.email,
                subject=render(template.subject, data),
                body=render(template.body, data),
                template_id=template.id,
                sender=sender,
                reply_to=reply_to,
                user_id=None,
                remember=False,
                automatic=True,
                idempotency_key=f"sollecito-auto-{overdue.item.key}-{step}",
            )
        except ResendError:
            db.rollback()
            report.failed += 1
            continue
        audit.record(
            db, "dunning_sent", item=overdue.item.key, to=record.to_email, automatic=True, step=step
        )
        db.commit()
        report.sent += 1
    return report
