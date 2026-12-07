import secrets
from datetime import datetime
from enum import StrEnum

from sqlalchemy import BigInteger, DateTime, Enum, ForeignKey, String, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class Role(StrEnum):
    """The three roles of the app (ADR-0004)."""

    ADMIN = "admin"
    AMMINISTRAZIONE = "amministrazione"
    OPERATORE = "operatore"


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    # Always stored lowercase (schemas.py takes care of it), so "Mario@x.it"
    # and "mario@x.it" are the same user.
    email: Mapped[str] = mapped_column(String(254), unique=True)
    name: Mapped[str] = mapped_column(String(100))
    # In the database it is text with a constraint that only accepts the three
    # roles: a misspelled role cannot get in, not even through a manual query.
    role: Mapped[Role] = mapped_column(
        Enum(
            Role,
            name="role",
            native_enum=False,
            create_constraint=True,
            length=20,
            values_callable=lambda roles: [role.value for role in roles],
        )
    )
    # Never the password: only its argon2 hash (see security.py).
    password_hash: Mapped[str] = mapped_column(String(255))
    # True for users created by the admin with a temporary password.
    must_change_password: Mapped[bool] = mapped_column(default=False)

    # The 2FA secret is encrypted: whoever reads it could generate the codes.
    totp_secret_encrypted: Mapped[str | None] = mapped_column(String(255))
    totp_enabled: Mapped[bool] = mapped_column(default=False)
    # The last 30-second step used successfully. A code that was already used
    # is not accepted a second time, even before it expires.
    totp_last_step: Mapped[int | None] = mapped_column(BigInteger)

    is_active: Mapped[bool] = mapped_column(default=True)
    failed_attempts: Mapped[int] = mapped_column(default=0)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class UserSession(Base):
    """A login session. The browser cookie holds a random token; here we only
    store its SHA-256 hash, so whoever reads the database cannot use other
    people's sessions.
    """

    __tablename__ = "sessions"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    # True between the right password and the 2FA code: the session can only
    # complete the login, it gives access to nothing else.
    pending_2fa: Mapped[bool] = mapped_column(default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ip: Mapped[str | None] = mapped_column(String(45))
    user_agent: Mapped[str | None] = mapped_column(String(255))
    # The identifier shown on the Devices page: never the id, which is the hash
    # of the cookie token.
    public_id: Mapped[str] = mapped_column(
        String(32), unique=True, default=lambda: secrets.token_urlsafe(16)
    )
    # "Remember this device": 30 days instead of 12 hours.
    long_lived: Mapped[bool] = mapped_column(default=False)

    user: Mapped[User] = relationship(lazy="joined")


class DeviceLink(Base):
    """A QR login in progress (ADR-0003), like WhatsApp Web.

    The computer typed email and password (pending session) and shows a QR with
    a random code. The phone, already logged in with two-factor authentication
    and belonging to the same user, scans the QR and approves: the computer is
    in. Only the hash of the code is stored; it is valid for 2 minutes and
    once.
    """

    __tablename__ = "device_links"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    session_id: Mapped[str] = mapped_column(
        ForeignKey("sessions.id", ondelete="CASCADE"), unique=True
    )
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    remember: Mapped[bool] = mapped_column(default=False)

    session: Mapped[UserSession] = relationship(lazy="joined")
