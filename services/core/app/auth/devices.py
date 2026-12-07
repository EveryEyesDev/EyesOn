"""QR login from the phone and linked devices (ADR-0003).

Like WhatsApp Web:
1. on the computer, email and password -> a "pending" session (as with the 2FA
   code);
2. the computer asks for a QR (POST /auth/qr/start) and shows it; meanwhile it
   asks every 2 seconds whether it was approved (GET /auth/qr/status);
3. on the phone, already logged in with two-factor authentication, the user
   scans the QR: the phone sees which browser is asking to log in (POST
   /auth/qr/inspect) and approves (POST /auth/qr/approve);
4. at the computer's next poll the pending session becomes a real session, with
   a new token.

Security (OWASP ASVS V3):
- the QR holds a random 256-bit code; the database only stores its hash;
- it is valid for 2 minutes, once, and tied to the pending session that asked
  for it (that is, to whoever already typed the right password);
- only a phone of the SAME user with a full session can approve: a code of
  another user answers like a non-existent one;
- the phone shows browser, system and IP of the requester, so a QR that is not
  on your own screen gets noticed;
- on approval the computer receives a new token (no session fixation);
- the main device is always the phone: only a computer asks for the QR and only
  a phone approves it, told apart by the user agent. This is not a defence (the
  user agent can be faked, and a full session of the same user is needed
  anyway): it just prevents using the flow backwards by mistake.

Devices: the list of your own open sessions, with the option to close one
(GET/DELETE /auth/devices).
"""

import re
from datetime import datetime, timedelta
from typing import Annotated, Literal

import segno
from fastapi import APIRouter, HTTPException, Path, Request, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import delete, select

from app import audit
from app.auth import security
from app.auth.dependencies import CurrentUser, Db, FullSession, PendingSession
from app.auth.models import DeviceLink, UserSession
from app.auth.sessions import client_ip, end_session, start_session
from app.notifications import events

router = APIRouter(prefix="/auth", tags=["autenticazione"])

LINK_LIFETIME = timedelta(minutes=2)
# The text in the QR: the prefix tells the phone reader that it is one of our
# QR codes and not just anything scanned by mistake.
QR_PREFIX = "EYESON-LOGIN1:"
PHONE_ONLY = HTTPException(
    status.HTTP_403_FORBIDDEN, "Il QR si inquadra con il telefono, non con il computer"
)
COMPUTER_ONLY = HTTPException(
    status.HTTP_409_CONFLICT,
    "Dal telefono si entra con il codice: il QR serve per far entrare un computer",
)
NOT_FOUND = HTTPException(status.HTTP_404_NOT_FOUND, "Codice non valido o scaduto: rigenera il QR")

LinkCode = Annotated[str, Field(min_length=20, max_length=100, pattern=r"^[A-Za-z0-9_\-]+$")]


class QrStartOut(BaseModel):
    qr_code: str
    expires_at: datetime


class QrStatusOut(BaseModel):
    status: Literal["pending", "approved", "expired"]


class LinkRequest(BaseModel):
    code: LinkCode


class ApproveRequest(LinkRequest):
    # "Remember this computer for 30 days"; otherwise the usual 12 hours.
    remember: bool = True


class LinkInfo(BaseModel):
    device: str
    ip: str | None
    requested_at: datetime


class DeviceOut(BaseModel):
    id: str
    device: str
    ip: str | None
    created_at: datetime
    last_seen_at: datetime
    expires_at: datetime
    long_lived: bool
    current: bool


@router.post("/qr/start")
def qr_start(session: PendingSession, db: Db) -> QrStartOut:
    if not session.user.totp_enabled:
        # At first login there is no linked phone yet: two-factor setup comes
        # first.
        raise HTTPException(status.HTTP_409_CONFLICT, "Configura prima la verifica in due passaggi")
    if is_phone(session.user_agent):
        raise COMPUTER_ONLY
    # One QR per session: the new one replaces the old one.
    db.execute(delete(DeviceLink).where(DeviceLink.session_id == session.id))
    code, code_hash = security.new_session_token()
    expires = security.utc_now() + LINK_LIFETIME
    db.add(
        DeviceLink(id=code_hash, session_id=session.id, user_id=session.user_id, expires_at=expires)
    )
    db.commit()
    qr = segno.make_qr(f"{QR_PREFIX}{code}", error="m").svg_data_uri(scale=6, border=2)
    return QrStartOut(qr_code=qr, expires_at=expires)


@router.get("/qr/status")
def qr_status(session: PendingSession, request: Request, response: Response, db: Db) -> QrStatusOut:
    link = db.scalar(select(DeviceLink).where(DeviceLink.session_id == session.id))
    if link is None or (link.approved_at is None and link.expires_at <= security.utc_now()):
        return QrStatusOut(status="expired")
    if link.approved_at is None:
        return QrStatusOut(status="pending")
    # Approved: the pending session becomes a real one, with a new token. The
    # QR is no longer valid (its row goes away with the pending session).
    user = session.user
    user.failed_attempts = 0
    user.locked_until = None
    remember = link.remember
    db.delete(session)
    db.flush()
    start_session(db, response, request, user, pending_2fa=False, long_lived=remember)
    audit.record(db, "login_ok", user=user, ip=client_ip(request), via="qr", remember=remember)
    db.commit()
    events.new_login(db, user, device_label(request.headers.get("user-agent")))
    return QrStatusOut(status="approved")


@router.post("/qr/inspect")
def qr_inspect(body: LinkRequest, user: CurrentUser, phone: FullSession, db: Db) -> LinkInfo:
    if not is_phone(phone.user_agent):
        raise PHONE_ONLY
    link = _open_link(db, body.code, user.id)
    return LinkInfo(
        device=device_label(link.session.user_agent),
        ip=link.session.ip,
        requested_at=link.created_at,
    )


@router.post("/qr/approve", status_code=status.HTTP_204_NO_CONTENT)
def qr_approve(
    body: ApproveRequest, user: CurrentUser, phone: FullSession, request: Request, db: Db
) -> None:
    if not is_phone(phone.user_agent):
        raise PHONE_ONLY
    link = _open_link(db, body.code, user.id)
    link.approved_at = security.utc_now()
    link.remember = body.remember
    audit.record(
        db,
        "device_linked",
        user=user,
        ip=client_ip(request),
        device=device_label(link.session.user_agent),
        requested_from=link.session.ip,
        approved_by=device_label(phone.user_agent),
        remember=body.remember,
    )
    db.commit()


@router.get("/devices")
def list_devices(session: FullSession, db: Db) -> list[DeviceOut]:
    sessions = db.scalars(
        select(UserSession)
        .where(UserSession.user_id == session.user_id, UserSession.pending_2fa.is_(False))
        .order_by(UserSession.last_seen_at.desc())
    ).all()
    now = security.utc_now()
    return [
        DeviceOut(
            id=s.public_id,
            device=device_label(s.user_agent),
            ip=s.ip,
            created_at=s.created_at or now,
            last_seen_at=s.last_seen_at,
            expires_at=s.expires_at,
            long_lived=s.long_lived,
            current=s.id == session.id,
        )
        for s in sessions
    ]


@router.delete("/devices/{device_id}", status_code=status.HTTP_204_NO_CONTENT)
def unlink_device(
    device_id: Annotated[str, Path(max_length=40)],
    session: FullSession,
    request: Request,
    response: Response,
    db: Db,
) -> None:
    target = db.scalar(
        select(UserSession).where(
            UserSession.public_id == device_id, UserSession.user_id == session.user_id
        )
    )
    if target is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Dispositivo non trovato")
    audit.record(
        db,
        "device_unlinked",
        user=session.user,
        ip=client_ip(request),
        device=device_label(target.user_agent),
        current=target.id == session.id,
    )
    if target.id == session.id:
        # Unlinking the device you are using is a logout.
        end_session(db, response, session)
    else:
        db.delete(target)
    db.commit()


def _open_link(db: Db, code: str, user_id: int) -> DeviceLink:
    """This user's QR if still valid; otherwise the same error for codes that
    do not exist, expired, were already used or belong to other users.
    """
    link = db.get(DeviceLink, security.hash_session_token(code))
    if (
        link is None
        or link.user_id != user_id
        or link.approved_at is not None
        or link.expires_at <= security.utc_now()
        or not link.session.pending_2fa
    ):
        raise NOT_FOUND
    return link


_BROWSERS = [
    ("Edge", r"Edg/"),
    ("Opera", r"OPR/"),
    ("Samsung Internet", r"SamsungBrowser/"),
    ("Firefox", r"Firefox/|FxiOS/"),
    ("Chrome", r"Chrome/|CriOS/"),
    ("Safari", r"Safari/"),
]
_SYSTEMS = [
    ("iPhone", r"iPhone"),
    ("iPad", r"iPad"),
    ("Android", r"Android"),
    ("Windows", r"Windows"),
    ("Mac", r"Macintosh|Mac OS X"),
    ("Linux", r"Linux"),
]


# A phone: iPhone, or Android with "Mobile" (Android tablets do not have it).
# Same rule as the frontend (lib/device.ts).
_PHONE = re.compile(r"iPhone|iPod|Android.*Mobile|Windows Phone")


def is_phone(user_agent: str | None) -> bool:
    return bool(_PHONE.search(user_agent or ""))


def device_label(user_agent: str | None) -> str:
    """ "Chrome on Windows" from the user agent: enough to recognise your own
    device, no library needed. If unclear, "Unknown browser".
    """
    text = user_agent or ""
    browser = next((name for name, pattern in _BROWSERS if re.search(pattern, text)), None)
    system = next((name for name, pattern in _SYSTEMS if re.search(pattern, text)), None)
    if browser and system:
        return f"{browser} su {system}"
    return browser or system or "Browser sconosciuto"
