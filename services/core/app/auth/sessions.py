"""Login sessions: create them, read them from the cookie, close them (ADR-0003)."""

from datetime import timedelta

from fastapi import Request, Response
from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.auth.models import User, UserSession
from app.auth.security import hash_session_token, new_session_token, utc_now

# The __Host- prefix makes the browser accept the cookie only if it is Secure,
# valid for the whole site and bound to the exact domain: a subdomain cannot
# overwrite it.
COOKIE_NAME = "__Host-sessione"

# Time to type the 2FA code after the password.
PENDING_2FA_LIFETIME = timedelta(minutes=5)
# After 2 idle hours you are logged out. Even while using it, after 12 hours
# you log in again.
IDLE_TIMEOUT = timedelta(hours=2)
MAX_LIFETIME = timedelta(hours=12)
# "Remember this device": 30 days, with logout after 7 days of inactivity. It
# can be closed at any time from the Devices page.
LONG_LIFETIME = timedelta(days=30)
LONG_IDLE_TIMEOUT = timedelta(days=7)
# We update last_seen_at at most once a minute, not on every request.
LAST_SEEN_RESOLUTION = timedelta(minutes=1)


def client_ip(request: Request) -> str | None:
    """Browser IP, only for the audit log.

    Behind Next.js the backend sees the IP of the Next server, so we read
    X-Forwarded-For. That header can be spoofed: this is why the IP is never
    used for security decisions (the lock after too many attempts is per
    account, not per IP).
    """
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()[:45]
    return request.client.host if request.client else None


def start_session(
    db: Session,
    response: Response,
    request: Request,
    user: User,
    *,
    pending_2fa: bool,
    long_lived: bool = False,
) -> UserSession:
    now = utc_now()
    token, token_hash = new_session_token()
    long_lived = long_lived and not pending_2fa
    if pending_2fa:
        lifetime = PENDING_2FA_LIFETIME
    else:
        lifetime = LONG_LIFETIME if long_lived else MAX_LIFETIME
    session = UserSession(
        id=token_hash,
        user_id=user.id,
        pending_2fa=pending_2fa,
        long_lived=long_lived,
        expires_at=now + lifetime,
        last_seen_at=now,
        ip=client_ip(request),
        user_agent=(request.headers.get("user-agent") or "")[:255] or None,
    )
    db.add(session)
    _set_cookie(response, token, lifetime)
    return session


def find_session(db: Session, request: Request) -> UserSession | None:
    """The cookie session, if it exists and is still valid. Expired ones are deleted."""
    token = request.cookies.get(COOKIE_NAME)
    if not token:
        return None
    session = db.get(UserSession, hash_session_token(token))
    if session is None:
        return None

    now = utc_now()
    idle = LONG_IDLE_TIMEOUT if session.long_lived else IDLE_TIMEOUT
    expired = session.expires_at <= now or (
        not session.pending_2fa and session.last_seen_at + idle <= now
    )
    if expired or not session.user.is_active:
        db.delete(session)
        db.commit()
        return None

    if now - session.last_seen_at >= LAST_SEEN_RESOLUTION:
        session.last_seen_at = now
        db.commit()
    return session


def end_session(db: Session, response: Response, session: UserSession | None) -> None:
    if session is not None:
        db.delete(session)
    response.delete_cookie(COOKIE_NAME, path="/", secure=True, httponly=True, samesite="strict")


def end_all_sessions(db: Session, user: User, *, keep: UserSession | None = None) -> None:
    """Close every session of a user (except, if given, the one in use)."""
    query = delete(UserSession).where(UserSession.user_id == user.id)
    if keep is not None:
        query = query.where(UserSession.id != keep.id)
    db.execute(query)


def _set_cookie(response: Response, token: str, lifetime: timedelta) -> None:
    response.set_cookie(
        COOKIE_NAME,
        token,
        max_age=int(lifetime.total_seconds()),
        path="/",
        # The page JavaScript cannot read it: an XSS attack cannot steal the
        # session.
        httponly=True,
        # Only travels over HTTPS. Browsers make an exception for localhost, so
        # it works in development too.
        secure=True,
        # The browser does not send it with requests started from other sites:
        # the first line of defence against CSRF.
        samesite="strict",
    )
