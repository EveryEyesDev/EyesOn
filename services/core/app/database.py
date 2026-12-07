import logging
from collections.abc import Callable, Iterator
from enum import StrEnum
from functools import lru_cache

from sqlalchemy import Engine, Enum, MetaData, Numeric, create_engine, text
from sqlalchemy.orm import DeclarativeBase, Session

from app.config import get_settings

logger = logging.getLogger(__name__)


class Base(DeclarativeBase):
    """Base class of every model: each table is a class that extends it."""

    # Fixed names for indexes and constraints (e.g. "uq_users_email"). Without
    # them PostgreSQL makes up different names on every database, and future
    # migrations that need to change them would not know how to find them.
    metadata = MetaData(
        naming_convention={
            "ix": "ix_%(column_0_label)s",
            "uq": "uq_%(table_name)s_%(column_0_name)s",
            "ck": "ck_%(table_name)s_%(constraint_name)s",
            "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
            "pk": "pk_%(table_name)s",
        }
    )


# Amounts: 12 digits before the decimal point and 2 after. Never float for
# money: 0.1 + 0.2 in floating point is 0.30000000000000004.
Money = Numeric(14, 2)


def enum_column(enum_class: type[StrEnum], name: str) -> Enum:
    """Column for an enum: in the database it is text with a CHECK constraint
    that only accepts the enum values (like roles, see auth/models.py).
    """
    return Enum(
        enum_class,
        name=name,
        native_enum=False,
        create_constraint=True,
        length=30,
        values_callable=lambda values: [value.value for value in values],
    )


@lru_cache
def get_engine() -> Engine:
    # The engine is created at the first request, not when the module is
    # imported: that way tests can run without a database. pool_pre_ping checks
    # the connection before using it. Needed because a serverless Postgres
    # closes idle connections (and scales to zero when nobody uses it).
    return create_engine(get_settings().database_dsn(), pool_pre_ping=True)


def get_db() -> Iterator[Session]:
    """One database session per request, closed when the request ends.

    Changes must be saved explicitly with db.commit(): if a request breaks
    halfway because of an error, nothing is left half-saved.
    """
    with Session(get_engine()) as session:
        yield session


def get_session_factory() -> Callable[[], Session]:
    """For work that goes on after the response (background): by then the
    request session is already closed, so it needs its own. It is a dependency
    so tests can replace it with their session.
    """
    return lambda: Session(get_engine())


def database_is_reachable() -> bool:
    try:
        with get_engine().connect() as connection:
            connection.execute(text("SELECT 1"))
        return True
    except Exception as error:
        # The reason goes to the server log (wrong password, database down,
        # unknown user...), otherwise whoever runs the backend only sees
        # "unreachable" and has to guess. It is not sent to the client: the
        # message contains the database host and user. Never the password,
        # psycopg never writes it.
        logger.warning("Database unreachable: %s", error)
        return False
