"""User management and audit log: admin role only (ADR-0004).

There is no self-registration: the admin creates users with a temporary
password, which the user has to change at first login.

Deleting a user and wiping the audit log cannot be undone (ADR-0020): the admin
types their password again and the operation always leaves a row in the log.
"""

from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Request, status
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError

from app import audit
from app.audit import AuditEntry
from app.auth import security
from app.auth.dependencies import AdminUser, Db
from app.auth.models import Role, User
from app.auth.schemas import (
    AuditEntryOut,
    PasswordReset,
    Reauthentication,
    UserCreate,
    UserOut,
    UserUpdate,
)
from app.auth.sessions import client_ip, end_all_sessions

router = APIRouter(tags=["amministrazione"])


@router.get("/users")
def list_users(admin: AdminUser, db: Db) -> list[UserOut]:
    users = db.scalars(select(User).order_by(User.name)).all()
    return [UserOut.model_validate(user) for user in users]


@router.post("/users", status_code=status.HTTP_201_CREATED)
def create_user(body: UserCreate, admin: AdminUser, request: Request, db: Db) -> UserOut:
    user = User(
        email=body.email,
        name=body.name,
        role=body.role,
        password_hash=security.hash_password(body.temporary_password),
        must_change_password=True,
    )
    db.add(user)
    try:
        # flush sends the INSERT without closing the transaction: we need the
        # new user's id for the audit log, and a duplicate email shows up right
        # away.
        db.flush()
    except IntegrityError:
        db.rollback()
        # "from None": the original SQL error is of no use to the API caller.
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Esiste già un utente con questa email"
        ) from None
    audit.record(
        db, "user_created", user=admin, ip=client_ip(request), target=user.email, role=user.role
    )
    db.commit()
    return UserOut.model_validate(user)


@router.patch("/users/{user_id}")
def update_user(
    user_id: int, body: UserUpdate, admin: AdminUser, request: Request, db: Db
) -> UserOut:
    user = _get_user(db, user_id)
    changes = body.model_dump(exclude_unset=True)

    # An admin cannot remove their own permissions or deactivate themselves: it
    # could leave the app with nobody able to administer it.
    if user.id == admin.id and (
        changes.get("role", Role.ADMIN) != Role.ADMIN or changes.get("is_active") is False
    ):
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "Non puoi togliere a te stesso il ruolo admin o disattivarti",
        )

    for field, value in changes.items():
        setattr(user, field, value)
    if changes.get("is_active") is False:
        # A deactivated user is logged out of every device immediately.
        end_all_sessions(db, user)

    audit.record(
        db, "user_updated", user=admin, ip=client_ip(request), target=user.email, changes=changes
    )
    db.commit()
    return UserOut.model_validate(user)


@router.post("/users/{user_id}/reset-password", status_code=status.HTTP_204_NO_CONTENT)
def reset_password(
    user_id: int, body: PasswordReset, admin: AdminUser, request: Request, db: Db
) -> None:
    """For whoever forgot their password: the admin sets a temporary one."""
    user = _get_user(db, user_id)
    user.password_hash = security.hash_password(body.temporary_password)
    user.must_change_password = True
    user.failed_attempts = 0
    user.locked_until = None
    end_all_sessions(db, user)
    audit.record(db, "password_reset", user=admin, ip=client_ip(request), target=user.email)
    db.commit()


@router.post("/users/{user_id}/reset-2fa", status_code=status.HTTP_204_NO_CONTENT)
def reset_2fa(user_id: int, admin: AdminUser, request: Request, db: Db) -> None:
    """For whoever lost their phone: they set up 2FA again at the next login."""
    user = _get_user(db, user_id)
    user.totp_enabled = False
    user.totp_secret_encrypted = None
    user.totp_last_step = None
    end_all_sessions(db, user)
    audit.record(db, "2fa_reset", user=admin, ip=client_ip(request), target=user.email)
    db.commit()


@router.delete("/users/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_user(
    user_id: int, body: Reauthentication, admin: AdminUser, request: Request, db: Db
) -> None:
    """Delete the user for good, even if already deactivated.

    Their sessions, devices and notifications go with them (ON DELETE CASCADE);
    audit rows, uploaded bank statements and syncs stay, without the link to
    the user (SET NULL).
    """
    user = _get_user(db, user_id)
    if user.id == admin.id:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Non puoi cancellare te stesso")
    _check_password(admin, body)
    target, role = user.email, user.role
    # Plain DELETE: the database takes care of the links with its own rules.
    db.execute(delete(User).where(User.id == user.id))
    db.expunge(user)
    audit.record(db, "user_deleted", user=admin, ip=client_ip(request), target=target, role=role)
    db.commit()


@router.post("/audit/reset")
def reset_audit(
    body: Reauthentication, admin: AdminUser, request: Request, db: Db
) -> dict[str, int]:
    """Empty the audit log. A single row stays: who wiped it, when, from which
    IP and how many rows there were. Whoever wipes it cannot hide it.
    """
    _check_password(admin, body)
    removed = db.scalar(select(func.count(AuditEntry.id))) or 0
    db.execute(delete(AuditEntry))
    audit.record(db, "audit_reset", user=admin, ip=client_ip(request), removed=removed)
    db.commit()
    return {"removed": removed}


@router.get("/audit")
def list_audit(
    admin: AdminUser, db: Db, limit: Annotated[int, Query(ge=1, le=500)] = 100
) -> list[AuditEntryOut]:
    entries = db.scalars(select(AuditEntry).order_by(AuditEntry.id.desc()).limit(limit)).all()
    return [
        AuditEntryOut(
            id=entry.id,
            created_at=entry.created_at,
            action=entry.action,
            user_email=entry.user.email if entry.user else None,
            ip=entry.ip,
            details=entry.details,
        )
        for entry in entries
    ]


def _check_password(admin: User, body: Reauthentication) -> None:
    if not security.verify_password(admin.password_hash, body.password):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Password non corretta")


def _get_user(db: Db, user_id: int) -> User:
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Utente non trovato")
    return user
