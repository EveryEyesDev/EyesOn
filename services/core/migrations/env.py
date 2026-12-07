"""Connect Alembic to our database and models.

Alembic runs this file for every command (upgrade, revision, check...).
"""

from alembic import context
from sqlalchemy import Connection

# Importing the models "registers" them in Base.metadata: without these imports
# Alembic would not know the tables exist.
import app.attribution.models  # noqa: F401
import app.audit  # noqa: F401
import app.auth.models  # noqa: F401
import app.bank.models  # noqa: F401
import app.contracts.models  # noqa: F401
import app.costs.models  # noqa: F401
import app.dunning.models  # noqa: F401
import app.fic.models  # noqa: F401
import app.notifications.models  # noqa: F401
import app.proforma.models  # noqa: F401
import app.reminders.models  # noqa: F401
import app.signature.models  # noqa: F401
from app.database import Base, get_engine


def run_migrations(connection: Connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=Base.metadata,
        # Compare column types too, not just their presence.
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


# Tests already pass an open connection to the test database (see
# tests/conftest.py). Otherwise we use the application one, which reads
# DATABASE_URL: credentials live only in the .env.
existing_connection = context.config.attributes.get("connection")
if existing_connection is not None:
    run_migrations(existing_connection)
else:
    with get_engine().connect() as connection:
        run_migrations(connection)
