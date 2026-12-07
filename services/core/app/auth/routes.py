"""Login with password and 2FA, logout, password change (ADR-0003).

Login happens in two steps:
1. POST /login with email and password -> session "waiting for 2FA"
2. POST /2fa/verify with the authenticator app code -> real session (at first
   login: POST /2fa/setup for the QR and POST /2fa/enable to turn it on)

With TWO_FACTOR_REQUIRED=false the second step does not exist: the right
password gives the real session straight away.
"""

from datetime import timedelta

from fastapi import APIRouter, HTTPException, Request, Response, status

from app import audit
from app.auth import security
from app.auth.dependencies import (
    AnySession,
    Db,
    FullSession,
    PendingSession,
    UserChangingPassword,
    must_change_password,
)
from app.auth.devices import device_label
from app.auth.models import User, UserSession
from app.auth.schemas import (
    ChangePasswordRequest,
    LoginRequest,
    LoginResponse,
    TotpCodeRequest,
    TotpSetupResponse,
    UserOut,
)
from app.auth.sessions import client_ip, end_all_sessions, end_session, start_session
from app.config import get_settings
from app.notifications import events

router = APIRouter(prefix="/auth", tags=["autenticazione"])

# After 5 failures (password or 2FA code) the account is locked for 15 minutes.
# The lock is per account, not per IP: whoever tries passwords from a thousand
# different IPs is stopped all the same.
MAX_FAILED_ATTEMPTS = 5
LOCK_DURATION = timedelta(minutes=15)

# Same message for an unknown email and a wrong password: we do not tell a
# stranger which emails are registered.
WRONG_CREDENTIALS = HTTPException(status.HTTP_401_UNAUTHORIZED, "Email o password non corretti")
TOO_MANY_ATTEMPTS = HTTPException(
    status.HTTP_429_TOO_MANY_REQUESTS, "Troppi tentativi sbagliati, riprova tra 15 minuti"
)
WRONG_CODE = HTTPException(status.HTTP_401_UNAUTHORIZED, "Codice non valido")


@router.post("/login")
def login(body: LoginRequest, request: Request, response: Response, db: Db) -> LoginResponse:
    ip = client_ip(request)
    user = db.query(User).filter(User.email == body.email).one_or_none()

    if user is None or not user.is_active:
        security.waste_password_check(body.password)
        audit.record(db, "login_failed", ip=ip, email=body.email, reason="unknown_or_inactive")
        db.commit()
        raise WRONG_CREDENTIALS

    if _is_locked(user):
        # Even with the right password: while the lock lasts, nobody gets in.
        raise TOO_MANY_ATTEMPTS

    if not security.verify_password(user.password_hash, body.password):
        _register_failure(db, user, ip, reason="wrong_password")
        raise WRONG_CREDENTIALS

    if security.password_needs_rehash(user.password_hash):
        user.password_hash = security.hash_password(body.password)

    if not get_settings().two_factor_required:
        # Two-factor authentication switched off: the password is enough. The
        # lock after 5 failures stays.
        _complete_login(db, user, request, response, long_lived=body.remember, via="password")
        return LoginResponse(next_step="done")

    start_session(db, response, request, user, pending_2fa=True)
    audit.record(db, "password_ok", user=user, ip=ip)
    db.commit()
    return LoginResponse(next_step="verify_2fa" if user.totp_enabled else "setup_2fa")


@router.post("/2fa/setup")
def setup_2fa(session: PendingSession, db: Db) -> TotpSetupResponse:
    user = session.user
    if user.totp_enabled:
        # An active 2FA can only be changed through the admin (reset), never
        # from a session that only passed the password.
        raise HTTPException(status.HTTP_409_CONFLICT, "La verifica in due passaggi è già attiva")

    secret = security.new_totp_secret()
    user.totp_secret_encrypted = security.encrypt(secret)
    db.commit()
    return TotpSetupResponse(qr_code=security.totp_qr_code(secret, user.email), secret=secret)


@router.post("/2fa/enable", status_code=status.HTTP_204_NO_CONTENT)
def enable_2fa(
    body: TotpCodeRequest, session: PendingSession, request: Request, response: Response, db: Db
) -> None:
    user = session.user
    if user.totp_enabled or user.totp_secret_encrypted is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Configura prima la verifica in due passaggi")
    _check_code(db, user, body.code, request)
    user.totp_enabled = True
    audit.record(db, "2fa_enabled", user=user, ip=client_ip(request))
    _complete_login(db, user, request, response, pending=session, long_lived=body.remember)


@router.post("/2fa/verify", status_code=status.HTTP_204_NO_CONTENT)
def verify_2fa(
    body: TotpCodeRequest, session: PendingSession, request: Request, response: Response, db: Db
) -> None:
    user = session.user
    if not user.totp_enabled or user.totp_secret_encrypted is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Configura prima la verifica in due passaggi")
    _check_code(db, user, body.code, request)
    _complete_login(db, user, request, response, pending=session, long_lived=body.remember)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(session: AnySession, request: Request, response: Response, db: Db) -> None:
    if session is not None:
        audit.record(db, "logout", user=session.user, ip=client_ip(request))
    end_session(db, response, session)
    db.commit()


@router.get("/me")
def me(user: UserChangingPassword) -> UserOut:
    # The frontend sends users to the "Change password" page only if the
    # requirement really applies; the admin's user list shows the raw value
    # instead.
    out = UserOut.model_validate(user)
    return out.model_copy(update={"must_change_password": must_change_password(user)})


@router.post("/password", status_code=status.HTTP_204_NO_CONTENT)
def change_password(
    body: ChangePasswordRequest, session: FullSession, request: Request, db: Db
) -> None:
    # FullSession and not CurrentUser: whoever has a temporary password must be
    # able to get here precisely to change it.
    user = session.user
    if not security.verify_password(user.password_hash, body.current_password):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "La password attuale non è corretta")
    if body.new_password == body.current_password:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "La nuova password deve essere diversa")

    user.password_hash = security.hash_password(body.new_password)
    user.must_change_password = False
    # Whoever was logged in elsewhere with the old password is kicked out: if
    # someone had stolen it, their session ends now.
    end_all_sessions(db, user, keep=session)
    audit.record(db, "password_changed", user=user, ip=client_ip(request))
    db.commit()


def _is_locked(user: User) -> bool:
    return user.locked_until is not None and user.locked_until > security.utc_now()


def _register_failure(db: Db, user: User, ip: str | None, *, reason: str) -> None:
    user.failed_attempts += 1
    audit.record(db, "login_failed", user=user, ip=ip, reason=reason)
    if user.failed_attempts >= MAX_FAILED_ATTEMPTS:
        user.locked_until = security.utc_now() + LOCK_DURATION
        user.failed_attempts = 0
        audit.record(db, "account_locked", user=user, ip=ip)
    db.commit()


def _check_code(db: Db, user: User, code: str, request: Request) -> None:
    if _is_locked(user):
        raise TOO_MANY_ATTEMPTS
    secret = security.decrypt(user.totp_secret_encrypted or "")
    step = security.verify_totp(secret, code, user.totp_last_step)
    if step is None:
        _register_failure(db, user, client_ip(request), reason="wrong_2fa_code")
        raise WRONG_CODE
    user.totp_last_step = step


def _complete_login(
    db: Db,
    user: User,
    request: Request,
    response: Response,
    *,
    pending: UserSession | None = None,
    long_lived: bool = False,
    via: str = "codice",
) -> None:
    """Password and code are right: the temporary session is replaced by a new
    one, with a new token. Whoever saw the first token (session fixation) gets
    nothing. Without two-factor authentication there is no temporary session.
    """
    if pending is not None:
        db.delete(pending)
        db.flush()
    user.failed_attempts = 0
    user.locked_until = None
    start_session(db, response, request, user, pending_2fa=False, long_lived=long_lived)
    audit.record(db, "login_ok", user=user, ip=client_ip(request), via=via, remember=long_lived)
    db.commit()
    events.new_login(db, user, device_label(request.headers.get("user-agent")))
