"""Dunning API (ADR-0011), manual and automatic."""

import re
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import AfterValidator, BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app import audit
from app.auth.dependencies import Db, require_role
from app.auth.models import Role, User
from app.auth.security import utc_now
from app.auth.sessions import client_ip
from app.config import get_settings
from app.dunning import service
from app.dunning.models import DunningEmail, DunningTemplate
from app.dunning.resend import ResendClient, ResendError

router = APIRouter(tags=["solleciti"])

StaffUser = Annotated[User, Depends(require_role(Role.ADMIN, Role.AMMINISTRAZIONE))]
ItemKey = Annotated[str, Field(max_length=40, pattern=r"^[a-z-]+:[0-9]+$")]
# A single address, without spaces, commas, semicolons or angle brackets: no
# extra recipients hidden in the field.
RECIPIENT = re.compile(r"[^@\s,;<>\"'()]+@[^@\s,;<>\"'()]+\.[A-Za-z]{2,}")


def _recipient(value: str) -> str:
    value = value.strip()
    if not RECIPIENT.fullmatch(value):
        raise ValueError("Email non valida")
    return value


Recipient = Annotated[str, Field(min_length=6, max_length=254), AfterValidator(_recipient)]


def resend_client() -> ResendClient:
    """The Resend client; tests replace it with a fake one."""
    key = get_settings().resend_api_key
    return ResendClient(key.get_secret_value() if key else "")


Resend = Annotated[ResendClient, Depends(resend_client)]


class OverdueOut(BaseModel):
    key: str
    kind: str
    counterparty: str
    number: str | None
    date: date
    due_date: date | None
    overdue_days: int
    total: Decimal
    left: Decimal
    centers: list[str]
    email: str | None
    sent_count: int
    last_sent: datetime | None
    # When the next reminder will go out on its own (with automatic dunning
    # on): empty if the email is missing or two were already sent.
    auto_next: date | None


class AutoSettings(BaseModel):
    auto_enabled: bool
    first_after_days: Annotated[int, Field(ge=1, le=90)]
    repeat_after_days: Annotated[int, Field(ge=1, le=90)]


class DunningOverview(BaseModel):
    # Without a Resend key and sender, overdue items are visible but nothing
    # can be sent.
    configured: bool
    sender: str
    auto: AutoSettings
    # Why automatic dunning is on but paused (old bank statement...).
    auto_paused: str | None
    bank_up_to: date | None
    items: list[OverdueOut]


class TemplateIn(BaseModel):
    name: Annotated[str, Field(min_length=1, max_length=80)]
    subject: Annotated[str, Field(min_length=1, max_length=200)]
    body: Annotated[str, Field(min_length=1, max_length=10_000)]


class TemplateOut(TemplateIn):
    id: int


class PreviewRequest(BaseModel):
    item: ItemKey
    template_id: int


class Draft(BaseModel):
    to: str | None
    subject: str
    body: str


class SendRequest(BaseModel):
    item: ItemKey
    to: Recipient
    subject: Annotated[str, Field(min_length=1, max_length=200)]
    body: Annotated[str, Field(min_length=1, max_length=10_000)]
    template_id: int | None = None
    # Remember the address for the next reminders to this operator.
    remember: bool = True


class SentOut(BaseModel):
    id: int
    item_key: str
    document_label: str
    to_email: str
    subject: str
    body: str
    sent_at: datetime
    sent_by: str | None
    automatic: bool


@router.get("/dunning")
def overview(user: StaffUser, db: Db) -> DunningOverview:
    today = date.today()
    settings = get_settings()
    auto = service.dunning_settings(db)
    db.commit()
    show_next = auto.auto_enabled and settings.dunning_configured
    return DunningOverview(
        configured=settings.dunning_configured,
        sender=settings.dunning_sender,
        auto=AutoSettings(
            auto_enabled=auto.auto_enabled,
            first_after_days=auto.first_after_days,
            repeat_after_days=auto.repeat_after_days,
        ),
        auto_paused=service.auto_pause(db, auto, today, settings.dunning_configured),
        bank_up_to=service.bank_up_to(db),
        items=[
            OverdueOut(
                key=o.item.key,
                kind=o.item.kind,
                counterparty=o.item.counterparty,
                number=o.item.number,
                date=o.item.date,
                due_date=o.item.due_date,
                overdue_days=(today - (o.item.due_date or o.item.date)).days,
                total=o.item.total,
                left=o.item.left,
                centers=sorted(o.item.centers.values()),
                email=o.email,
                sent_count=o.sent_count,
                last_sent=o.last_sent,
                auto_next=service.next_auto(o, auto, today) if show_next else None,
            )
            for o in service.overdue_items(db, today)
        ],
    )


@router.put("/dunning/settings")
def save_settings(body: AutoSettings, user: StaffUser, request: Request, db: Db) -> AutoSettings:
    """Turn automatic dunning on or off and change its days."""
    row = service.dunning_settings(db)
    row.auto_enabled = body.auto_enabled
    row.first_after_days = body.first_after_days
    row.repeat_after_days = body.repeat_after_days
    row.updated_by_id = user.id
    row.updated_at = utc_now()
    audit.record(
        db,
        "dunning_auto_settings",
        user=user,
        ip=client_ip(request),
        enabled=body.auto_enabled,
        first_after_days=body.first_after_days,
        repeat_after_days=body.repeat_after_days,
    )
    db.commit()
    return body


@router.get("/dunning/templates")
def list_templates(user: StaffUser, db: Db) -> list[TemplateOut]:
    rows = db.scalars(select(DunningTemplate).order_by(DunningTemplate.id)).all()
    return [TemplateOut(id=t.id, name=t.name, subject=t.subject, body=t.body) for t in rows]


def _save_template(db: Db, template: DunningTemplate, body: TemplateIn) -> TemplateOut:
    template.name = body.name.strip()
    template.subject = " ".join(body.subject.split())
    template.body = body.body.strip()
    db.add(template)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Esiste già un modello con questo nome"
        ) from None
    return TemplateOut(
        id=template.id, name=template.name, subject=template.subject, body=template.body
    )


@router.post("/dunning/templates", status_code=status.HTTP_201_CREATED)
def create_template(body: TemplateIn, user: StaffUser, db: Db) -> TemplateOut:
    return _save_template(db, DunningTemplate(), body)


def _template(db: Db, template_id: int) -> DunningTemplate:
    template = db.get(DunningTemplate, template_id)
    if template is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Modello non trovato")
    return template


@router.put("/dunning/templates/{template_id}")
def update_template(template_id: int, body: TemplateIn, user: StaffUser, db: Db) -> TemplateOut:
    return _save_template(db, _template(db, template_id), body)


@router.delete("/dunning/templates/{template_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_template(template_id: int, user: StaffUser, db: Db) -> None:
    db.delete(_template(db, template_id))
    db.commit()


@router.post("/dunning/preview")
def preview(body: PreviewRequest, user: StaffUser, db: Db) -> Draft:
    """The reminder ready to review: placeholders already replaced."""
    try:
        item = service.find_item(db, body.item)
    except service.DunningError as error:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(error)) from None
    template = _template(db, body.template_id)
    data = service.values(item)
    return Draft(
        to=service.suggested_emails(db, [item]).get(item.key),
        subject=service.render(template.subject, data),
        body=service.render(template.body, data),
    )


@router.post("/dunning/send", status_code=status.HTTP_201_CREATED)
def send(body: SendRequest, user: StaffUser, request: Request, db: Db, client: Resend) -> SentOut:
    settings = get_settings()
    if not settings.dunning_configured:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "Invio email non configurato: servono RESEND_API_KEY e DUNNING_SENDER sul server",
        )
    try:
        item = service.find_item(db, body.item)
        record = service.send(
            db,
            client,
            item=item,
            to=str(body.to),
            subject=body.subject,
            body=body.body,
            template_id=body.template_id,
            sender=settings.dunning_sender,
            reply_to=settings.dunning_reply_to or None,
            user_id=user.id,
            remember=body.remember,
        )
    except service.DunningError as error:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(error)) from None
    except ResendError as error:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(error)) from None
    finally:
        client.close()
    audit.record(
        db,
        "dunning_sent",
        user=user,
        ip=client_ip(request),
        item=item.key,
        to=record.to_email,
    )
    db.commit()
    return _sent_out(record, user.name)


def _sent_out(record: DunningEmail, sent_by: str | None) -> SentOut:
    return SentOut(
        id=record.id,
        item_key=record.item_key,
        document_label=record.document_label,
        to_email=record.to_email,
        subject=record.subject,
        body=record.body,
        sent_at=record.sent_at,
        sent_by=sent_by,
        automatic=record.automatic,
    )


@router.get("/dunning/history")
def history(
    user: StaffUser,
    db: Db,
    item: Annotated[str | None, Query(max_length=40, pattern=r"^[a-z-]+:[0-9]+$")] = None,
) -> list[SentOut]:
    """The last reminders sent (for one item, if given)."""
    query = select(DunningEmail, User.name).outerjoin(User, DunningEmail.sent_by_id == User.id)
    if item:
        query = query.where(DunningEmail.item_key == item)
    rows = db.execute(query.order_by(DunningEmail.sent_at.desc()).limit(100)).all()
    return [_sent_out(record, name) for record, name in rows]
