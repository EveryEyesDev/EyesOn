"""Endpoint guards: who can call what.

In Laravel these are the auth and can: middleware. Here they are FastAPI
dependencies: an endpoint that declares `user: CurrentUser` only runs if the
request has a valid session, otherwise FastAPI answers 401 on its own.
"""

from collections.abc import Callable
from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.auth.models import Role, User, UserSession
from app.auth.sessions import find_session
from app.config import get_settings
from app.database import get_db

Db = Annotated[Session, Depends(get_db)]

NOT_LOGGED_IN = HTTPException(status.HTTP_401_UNAUTHORIZED, "Accesso richiesto")


def _full_session(request: Request, db: Db) -> UserSession:
    session = find_session(db, request)
    if session is None or session.pending_2fa:
        raise NOT_LOGGED_IN
    return session


def _pending_session(request: Request, db: Db) -> UserSession:
    session = find_session(db, request)
    if session is None or not session.pending_2fa:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Sessione di login scaduta, rientra")
    return session


def _any_session(request: Request, db: Db) -> UserSession | None:
    return find_session(db, request)


FullSession = Annotated[UserSession, Depends(_full_session)]
PendingSession = Annotated[UserSession, Depends(_pending_session)]
AnySession = Annotated[UserSession | None, Depends(_any_session)]


def _user_allowed_to_change_password(session: FullSession) -> User:
    return session.user


def must_change_password(user: User) -> bool:
    """Whether the user must change the password before anything else: they
    have a temporary password and the requirement is on (ADR-0003).
    """
    return user.must_change_password and get_settings().password_change_required


def _current_user(session: FullSession) -> User:
    # Whoever has a temporary password can only change it (and log out).
    if must_change_password(session.user):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Devi prima cambiare la password")
    return session.user


UserChangingPassword = Annotated[User, Depends(_user_allowed_to_change_password)]
CurrentUser = Annotated[User, Depends(_current_user)]


def require_role(*roles: Role) -> Callable[[User], User]:
    """Dependency that only lets the given roles through. Usage:
    `user: Annotated[User, Depends(require_role(Role.ADMIN))]`.
    """

    def check(user: CurrentUser) -> User:
        if user.role not in roles:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Non hai i permessi per questa azione")
        return user

    return check


AdminUser = Annotated[User, Depends(require_role(Role.ADMIN))]
