"""Push notification API: browser subscription, test notification and choice of
the types to receive (ADR-0012).
"""

from collections.abc import Callable
from datetime import date
from typing import Annotated, Literal

import httpx2
from fastapi import APIRouter, Depends, HTTPException, Path, Request, status
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, select

from app import audit
from app.auth.dependencies import CurrentUser, Db
from app.auth.sessions import client_ip
from app.config import get_settings
from app.notifications import push, service
from app.notifications.kinds import BY_KEY, available
from app.notifications.models import NotificationPreference, PushSubscription

router = APIRouter(prefix="/notifications", tags=["notifiche"])

# A user with a phone, a home PC and an office PC has three: ten are enough,
# and the table does not fill up if someone registers over and over.
MAX_SUBSCRIPTIONS_PER_USER = 10


def get_push_http() -> Callable[[], httpx2.Client]:
    # Like for FIC and YouSign: tests replace it with a fake push service.
    return httpx2.Client


PushHttp = Annotated[Callable[[], httpx2.Client], Depends(get_push_http)]


class PushKeys(BaseModel):
    p256dh: Annotated[str, Field(min_length=20, max_length=200, pattern=r"^[A-Za-z0-9_\-=]+$")]
    auth: Annotated[str, Field(min_length=8, max_length=100, pattern=r"^[A-Za-z0-9_\-=]+$")]


class SubscriptionIn(BaseModel):
    endpoint: Annotated[str, Field(max_length=1000)]
    keys: PushKeys

    @field_validator("endpoint")
    @classmethod
    def known_push_service(cls, value: str) -> str:
        if not push.is_allowed_endpoint(value):
            raise ValueError("Servizio push non riconosciuto")
        return value


class Unsubscribe(BaseModel):
    endpoint: Annotated[str, Field(max_length=1000)]


class PushConfig(BaseModel):
    configured: bool
    public_key: str | None


@router.get("/config")
def push_config(user: CurrentUser) -> PushConfig:
    settings = get_settings()
    if not settings.push_configured or settings.vapid_private_key is None:
        return PushConfig(configured=False, public_key=None)
    key = push.public_key(settings.vapid_private_key.get_secret_value())
    return PushConfig(configured=True, public_key=key)


@router.post("/subscriptions", status_code=status.HTTP_204_NO_CONTENT)
def subscribe(body: SubscriptionIn, user: CurrentUser, request: Request, db: Db) -> None:
    if not get_settings().push_configured:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Le notifiche non sono configurate")
    subscription = db.scalar(
        select(PushSubscription).where(PushSubscription.endpoint == body.endpoint)
    )
    if subscription is None:
        count = db.scalar(
            select(func.count(PushSubscription.id)).where(PushSubscription.user_id == user.id)
        )
        if (count or 0) >= MAX_SUBSCRIPTIONS_PER_USER:
            raise HTTPException(
                status.HTTP_409_CONFLICT, "Troppi dispositivi iscritti: disattivane uno"
            )
        subscription = PushSubscription(endpoint=body.endpoint)
        db.add(subscription)
    # Same browser used by another user (shared PC): it now belongs to whoever
    # is logged in, so notifications do not reach the wrong person.
    subscription.user_id = user.id
    subscription.p256dh = body.keys.p256dh
    subscription.auth = body.keys.auth
    audit.record(db, "push_subscribed", user=user, ip=client_ip(request))
    db.commit()


@router.delete("/subscriptions", status_code=status.HTTP_204_NO_CONTENT)
def unsubscribe(body: Unsubscribe, user: CurrentUser, db: Db) -> None:
    # Only your own: a user cannot switch off someone else's notifications.
    subscription = db.scalar(
        select(PushSubscription).where(
            PushSubscription.endpoint == body.endpoint, PushSubscription.user_id == user.id
        )
    )
    if subscription is not None:
        db.delete(subscription)
        db.commit()


@router.post("/test")
def test_notification(user: CurrentUser, db: Db, http_factory: PushHttp) -> dict[str, int]:
    """Send a test notification to the browsers of the logged in user."""
    if not get_settings().push_configured:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Le notifiche non sono configurate")
    subscriptions = db.scalars(
        select(PushSubscription).where(PushSubscription.user_id == user.id)
    ).all()
    if not subscriptions:
        raise HTTPException(status.HTTP_409_CONFLICT, "Nessun dispositivo iscritto")
    message = service.Message(
        title="Notifiche attive",
        body=f"Da oggi ({date.today():%d/%m}) riceverai gli avvisi del gestionale.",
        url="/",
    )
    report = service.Report()
    with http_factory() as http:
        for subscription in subscriptions:
            result = service.deliver(db, http, subscription, message)
            report.sent += result.sent
            report.failed += result.failed
    db.commit()
    return {"sent": report.sent, "failed": report.failed}


class PreferenceOut(BaseModel):
    kind: str
    title: str
    description: str
    when: Literal["mattina", "subito"]
    enabled: bool


class PreferenceIn(BaseModel):
    enabled: bool


@router.get("/preferences")
def list_preferences(user: CurrentUser, db: Db) -> list[PreferenceOut]:
    """The notification types the user can receive, with their choice."""
    return [
        PreferenceOut(
            kind=kind.key,
            title=kind.title,
            description=kind.description,
            when=kind.when,
            enabled=service.wants(db, user, kind.key),
        )
        for kind in available(user.role)
    ]


@router.put("/preferences/{kind}", status_code=status.HTTP_204_NO_CONTENT)
def set_preference(
    kind: Annotated[str, Path(max_length=40)],
    body: PreferenceIn,
    user: CurrentUser,
    request: Request,
    db: Db,
) -> None:
    # Only the types of your own role: an operator does not turn on proforma
    # alerts (they would not see them anyway).
    if kind not in BY_KEY or user.role not in BY_KEY[kind].roles:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Tipo di notifica sconosciuto")
    choice = db.get(NotificationPreference, (user.id, kind)) or NotificationPreference(
        user_id=user.id, kind=kind
    )
    choice.enabled = body.enabled
    db.add(choice)
    audit.record(
        db,
        "notification_preference",
        user=user,
        ip=client_ip(request),
        kind=kind,
        enabled=body.enabled,
    )
    db.commit()
