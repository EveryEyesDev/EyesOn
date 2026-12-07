"""Setup shared by every test (pytest reads this file on its own).

- Every test starts from a clean configuration, set here.
- Tests that use the database run on eyeson_test, never on the development one:
  tables are created by the migrations at the start, and every test runs inside
  a transaction rolled back at the end. A test never sees data left by another
  one.
"""

import os
from collections.abc import Iterator
from contextlib import nullcontext
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db, get_session_factory
from app.main import create_app
from tests.helpers import ORIGIN

TEST_DATABASE_URL = os.environ.get(
    "TEST_DATABASE_URL", "postgresql+psycopg://eyeson:eyeson_local@localhost:5432/eyeson_test"
)


@pytest.fixture(autouse=True)
def settings(monkeypatch) -> Iterator[None]:
    # autouse: applies to every test, even the ones that do not ask for it.
    # Environment variables win over the .env file: since all of them are set
    # here, the development .env has no effect on the tests.
    monkeypatch.setenv("DATABASE_URL", TEST_DATABASE_URL)
    monkeypatch.setenv("ENCRYPTION_KEY", Fernet.generate_key().decode())
    monkeypatch.setenv("ALLOWED_HOSTS", '["testserver"]')
    monkeypatch.setenv("ALLOWED_ORIGINS", f'["{ORIGIN}"]')
    monkeypatch.setenv("ENVIRONMENT", "development")
    # Real Fatture in Cloud keys may live in the development .env: tests must
    # neither see nor use them. Tests that need FIC "configured" use fake keys
    # and the fake FIC (tests/fake_fic.py).
    monkeypatch.setenv("FIC_CLIENT_ID", "")
    monkeypatch.setenv("FIC_CLIENT_SECRET", "")
    monkeypatch.setenv("YOUSIGN_API_KEY", "")
    monkeypatch.setenv("YOUSIGN_WEBHOOK_SECRET", "")
    monkeypatch.setenv("VAPID_PRIVATE_KEY", "")
    monkeypatch.setenv("VAPID_SUBJECT", "")
    # Resend: dunning tests use a fake Resend.
    monkeypatch.setenv("RESEND_API_KEY", "")
    monkeypatch.setenv("DUNNING_SENDER", "")
    monkeypatch.setenv("DUNNING_REPLY_TO", "")
    # Tests exercise the full login, with the code; the password-only login has
    # its own tests, which switch the check off themselves.
    monkeypatch.setenv("TWO_FACTOR_REQUIRED", "true")
    monkeypatch.setenv("PASSWORD_CHANGE_REQUIRED", "true")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture(scope="session")
def db_engine() -> Iterator[Engine]:
    # These tests drop every table. If TEST_DATABASE_URL pointed to the real
    # database by mistake, we stop before doing any damage.
    if not (make_url(TEST_DATABASE_URL).database or "").endswith("_test"):
        pytest.exit("TEST_DATABASE_URL must point to a database whose name ends with _test")

    engine = create_engine(TEST_DATABASE_URL)
    with engine.begin() as connection:
        connection.execute(text("DROP SCHEMA public CASCADE"))
        connection.execute(text("CREATE SCHEMA public"))
        # Tables are created with the real migrations: this way tests also
        # check that the migrations work.
        config = Config(toml_file=str(Path(__file__).parents[1] / "pyproject.toml"))
        config.attributes["connection"] = connection
        command.upgrade(config, "head")
    yield engine
    engine.dispose()


@pytest.fixture
def db(db_engine) -> Iterator[Session]:
    connection = db_engine.connect()
    transaction = connection.begin()
    # Every commit() in the code becomes a SAVEPOINT inside this transaction,
    # which is rolled back entirely at the end of the test.
    session = Session(bind=connection, join_transaction_mode="create_savepoint")
    yield session
    session.close()
    transaction.rollback()
    connection.close()


@pytest.fixture
def client(db) -> Iterator[TestClient]:
    app = create_app()
    app.dependency_overrides[get_db] = lambda: db
    # Background work too (e.g. the FIC sync) uses the test session:
    # nullcontext lends it without closing it.
    app.dependency_overrides[get_session_factory] = lambda: lambda: nullcontext(db)
    # https because the session cookie is Secure: over http the test client
    # would not send it back, exactly like a browser.
    with TestClient(app, base_url=ORIGIN, headers={"Origin": ORIGIN}) as test_client:
        yield test_client
