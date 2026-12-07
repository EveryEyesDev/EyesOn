from datetime import timedelta

import pyotp
from sqlalchemy import select

from app.audit import AuditEntry
from app.auth.models import Role, User, UserSession
from app.auth.security import utc_now
from app.auth.sessions import COOKIE_NAME, IDLE_TIMEOUT
from app.config import get_settings
from tests.helpers import PASSWORD, add_session, create_user, log_in


def login(client, email="mario@esempio.it", password=PASSWORD):
    return client.post("/api/auth/login", json={"email": email, "password": password})


def actions(db) -> list[str]:
    return list(db.scalars(select(AuditEntry.action).order_by(AuditEntry.id)))


# --- Password
# --------------------------------------------------------------------


def test_wrong_password_and_unknown_email_give_the_same_error(client, db):
    create_user(db)
    wrong_password = login(client, password="password-sbagliata")
    unknown_email = login(client, email="nessuno@esempio.it")
    assert wrong_password.status_code == unknown_email.status_code == 401
    assert wrong_password.json() == unknown_email.json()
    assert actions(db) == ["login_failed", "login_failed"]


def test_uppercase_email_finds_the_same_user(client, db):
    create_user(db)
    assert login(client, email="  Mario@Esempio.IT ").status_code == 200


def test_account_is_locked_after_five_failures(client, db):
    create_user(db)
    for _ in range(5):
        assert login(client, password="password-sbagliata").status_code == 401
    # Even with the right password, nobody gets in now.
    assert login(client).status_code == 429
    assert "account_locked" in actions(db)


def test_deactivated_user_cannot_log_in(client, db):
    user, _ = create_user(db)
    user.is_active = False
    db.commit()
    assert login(client).status_code == 401


# --- Two-factor authentication
# ---------------------------------------------------


def test_password_alone_gives_no_access(client, db):
    create_user(db)
    assert login(client).json() == {"next_step": "verify_2fa"}
    assert client.get("/api/auth/me").status_code == 401


def test_first_login_sets_up_2fa(client, db):
    create_user(db, with_2fa=False)
    assert login(client).json() == {"next_step": "setup_2fa"}

    setup = client.post("/api/auth/2fa/setup").json()
    assert setup["qr_code"].startswith("data:image/svg+xml")
    code = pyotp.TOTP(setup["secret"]).now()
    assert client.post("/api/auth/2fa/enable", json={"code": code}).status_code == 204

    me = client.get("/api/auth/me").json()
    assert me["email"] == "mario@esempio.it"
    assert me["totp_enabled"] is True
    assert actions(db)[-2:] == ["2fa_enabled", "login_ok"]


def test_wrong_2fa_code_is_rejected(client, db):
    create_user(db)
    login(client)
    assert client.post("/api/auth/2fa/verify", json={"code": "000000"}).status_code == 401
    assert client.get("/api/auth/me").status_code == 401


def test_2fa_code_cannot_be_reused(client, db):
    _, secret = create_user(db)
    login(client)
    code = pyotp.TOTP(secret).now()
    assert client.post("/api/auth/2fa/verify", json={"code": code}).status_code == 204
    client.post("/api/auth/logout")

    login(client)
    assert client.post("/api/auth/2fa/verify", json={"code": code}).status_code == 401


def test_active_2fa_cannot_be_reset_with_the_password_alone(client, db):
    create_user(db)
    login(client)
    assert client.post("/api/auth/2fa/setup").status_code == 409


# --- Session and cookie
# ----------------------------------------------------------


def test_session_cookie_is_protected(client, db):
    _, secret = create_user(db)
    login(client)
    response = client.post("/api/auth/2fa/verify", json={"code": pyotp.TOTP(secret).now()})
    cookie = response.headers["set-cookie"]
    assert cookie.startswith(f"{COOKIE_NAME}=")
    for attribute in ("HttpOnly", "Secure", "SameSite=strict", "Path=/"):
        assert attribute.lower() in cookie.lower()


def test_session_token_changes_after_2fa(client, db):
    _, secret = create_user(db)
    login(client)
    pending_token = client.cookies.get(COOKIE_NAME)
    client.post("/api/auth/2fa/verify", json={"code": pyotp.TOTP(secret).now()})
    assert client.cookies.get(COOKIE_NAME) != pending_token
    # The temporary session no longer exists.
    assert db.scalar(select(UserSession).where(UserSession.pending_2fa)) is None


def test_logout_closes_the_session(client, db):
    _, secret = create_user(db)
    log_in(client, "mario@esempio.it", secret)
    assert client.post("/api/auth/logout").status_code == 204
    assert client.get("/api/auth/me").status_code == 401
    assert db.scalar(select(UserSession)) is None


def test_idle_session_expires(client, db):
    _, secret = create_user(db)
    log_in(client, "mario@esempio.it", secret)
    session = db.scalar(select(UserSession))
    session.last_seen_at = utc_now() - IDLE_TIMEOUT - timedelta(minutes=1)
    db.commit()
    assert client.get("/api/auth/me").status_code == 401


def test_request_from_another_site_is_rejected(client, db):
    create_user(db)
    other_site = client.post(
        "/api/auth/login",
        json={"email": "mario@esempio.it", "password": PASSWORD},
        headers={"Origin": "https://sito-malevolo.example"},
    )
    assert other_site.status_code == 403


# --- Temporary password
# ----------------------------------------------------------


def test_temporary_password_must_be_changed_first(client, db):
    _, secret = create_user(db, must_change_password=True)
    log_in(client, "mario@esempio.it", secret)

    assert client.get("/api/auth/me").json()["must_change_password"] is True
    assert client.get("/api/users").status_code == 403

    response = client.post(
        "/api/auth/password",
        json={"current_password": PASSWORD, "new_password": "la-mia-nuova-password"},
    )
    assert response.status_code == 204
    assert client.get("/api/auth/me").json()["must_change_password"] is False


def test_new_password_too_short_is_rejected(client, db):
    _, secret = create_user(db)
    log_in(client, "mario@esempio.it", secret)
    response = client.post(
        "/api/auth/password", json={"current_password": PASSWORD, "new_password": "corta"}
    )
    assert response.status_code == 422
    # The error says what is wrong, but does not echo the passwords.
    assert "corta" not in response.text
    assert PASSWORD not in response.text


def test_password_change_closes_the_other_sessions(client, db):
    user, secret = create_user(db)
    log_in(client, "mario@esempio.it", secret)
    add_session(db, user)

    client.post(
        "/api/auth/password",
        json={"current_password": PASSWORD, "new_password": "la-mia-nuova-password"},
    )
    remaining = db.scalars(select(UserSession).where(UserSession.user_id == user.id)).all()
    assert len(remaining) == 1
    assert db.get(User, user.id).must_change_password is False


# --- Two-factor authentication switched off
# --------------------------------------


def _without_2fa(monkeypatch):
    monkeypatch.setenv("TWO_FACTOR_REQUIRED", "false")
    get_settings.cache_clear()


def test_without_2fa_the_password_is_enough(client, db, monkeypatch):
    _without_2fa(monkeypatch)
    create_user(db)
    response = login(client)
    assert response.json() == {"next_step": "done"}
    assert client.get("/api/auth/me").status_code == 200
    session = db.scalars(select(UserSession)).one()
    assert not session.pending_2fa and not session.long_lived
    assert actions(db) == ["login_ok"]
    entry = db.scalars(select(AuditEntry).where(AuditEntry.action == "login_ok")).one()
    assert entry.details["via"] == "password"


def test_without_2fa_also_for_users_who_never_set_it_up(client, db, monkeypatch):
    _without_2fa(monkeypatch)
    create_user(db, with_2fa=False)
    assert login(client).json() == {"next_step": "done"}
    assert client.get("/api/auth/me").status_code == 200


def test_without_2fa_the_device_can_be_remembered(client, db, monkeypatch):
    _without_2fa(monkeypatch)
    create_user(db)
    client.post(
        "/api/auth/login",
        json={"email": "mario@esempio.it", "password": PASSWORD, "remember": True},
    )
    assert db.scalars(select(UserSession)).one().long_lived


def test_without_2fa_wrong_password_and_lock_still_apply(client, db, monkeypatch):
    _without_2fa(monkeypatch)
    create_user(db)
    for _ in range(5):
        assert login(client, password="password-sbagliata").status_code == 401
    assert client.get("/api/auth/me").status_code == 401
    assert login(client).status_code == 429


def test_with_2fa_on_remember_at_login_is_not_enough(client, db):
    # With the check on, "remember" at the first step opens nothing.
    create_user(db)
    response = client.post(
        "/api/auth/login",
        json={"email": "mario@esempio.it", "password": PASSWORD, "remember": True},
    )
    assert response.json() == {"next_step": "verify_2fa"}
    assert client.get("/api/auth/me").status_code == 401


def test_without_the_requirement_a_temporary_password_does_not_block(client, db, monkeypatch):
    monkeypatch.setenv("PASSWORD_CHANGE_REQUIRED", "false")
    get_settings.cache_clear()
    admin, secret = create_user(db, role=Role.ADMIN, must_change_password=True)
    log_in(client, "mario@esempio.it", secret)
    # The frontend does not redirect to "Change password" and the API answers.
    assert client.get("/api/auth/me").json()["must_change_password"] is False
    assert client.get("/api/users").status_code == 200
    # The admin still sees that the password is the temporary one.
    assert db.get(User, admin.id).must_change_password is True


def test_without_2fa_and_requirement_login_is_immediate(client, db, monkeypatch):
    # What a demo user sees: email, temporary password, logged in.
    monkeypatch.setenv("TWO_FACTOR_REQUIRED", "false")
    monkeypatch.setenv("PASSWORD_CHANGE_REQUIRED", "false")
    get_settings.cache_clear()
    create_user(db, with_2fa=False, must_change_password=True)
    assert login(client).json() == {"next_step": "done"}
    assert client.get("/api/auth/me").json()["must_change_password"] is False
    assert client.get("/api/notifications/preferences").status_code == 200
