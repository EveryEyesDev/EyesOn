"""Audit log of sensitive actions: who did what and when (ADR-0020)."""

from datetime import datetime
from typing import Any

from sqlalchemy import BigInteger, DateTime, ForeignKey, String, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, Session, mapped_column, relationship

from app.auth.models import User
from app.database import Base


class AuditEntry(Base):
    __tablename__ = "audit_log"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    # If a user is deleted their rows stay: only the link is lost. The audit
    # log must not disappear together with the user.
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    action: Mapped[str] = mapped_column(String(50))
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    ip: Mapped[str | None] = mapped_column(String(45))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )

    user: Mapped[User | None] = relationship(lazy="joined")


def record(
    db: Session,
    action: str,
    *,
    user: User | None = None,
    ip: str | None = None,
    **details: Any,
) -> None:
    """Add a row to the audit log. It does not commit: the row is saved
    together with the rest of the request's changes, or discarded with them.
    """
    db.add(AuditEntry(user_id=user.id if user else None, action=action, ip=ip, details=details))
