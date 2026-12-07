"""Test helpers: create users and go through the full login."""

from datetime import timedelta

import pyotp
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.auth import security
from app.auth.models import Role, User, UserSession

ORIGIN = "https://testserver"
PASSWORD = "una-password-lunga-di-test"


def create_user(
    db: Session,
    email: str = "mario@esempio.it",
    role: Role = Role.AMMINISTRAZIONE,
    *,
    with_2fa: bool = True,
    must_change_password: bool = False,
) -> tuple[User, str | None]:
    """Create a user directly in the database. Return (user, 2FA secret)."""
    secret = security.new_totp_secret() if with_2fa else None
    user = User(
        email=email,
        name="Mario Rossi",
        role=role,
        password_hash=security.hash_password(PASSWORD),
        must_change_password=must_change_password,
        totp_enabled=with_2fa,
        totp_secret_encrypted=security.encrypt(secret) if secret else None,
    )
    db.add(user)
    db.commit()
    return user, secret


def add_session(db: Session, user: User, session_id: str = "x" * 64) -> None:
    """One more active session, as if the user were logged in from another device."""
    db.add(
        UserSession(
            id=session_id,
            user_id=user.id,
            pending_2fa=False,
            expires_at=security.utc_now() + timedelta(hours=1),
            last_seen_at=security.utc_now(),
        )
    )
    db.commit()


def log_in(client: TestClient, email: str, secret: str) -> None:
    """Full login: password and 2FA code."""
    response = client.post("/api/auth/login", json={"email": email, "password": PASSWORD})
    assert response.json() == {"next_step": "verify_2fa"}
    code = pyotp.TOTP(secret).now()
    assert client.post("/api/auth/2fa/verify", json={"code": code}).status_code == 204
