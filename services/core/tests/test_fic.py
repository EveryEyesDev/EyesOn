from datetime import timedelta
from decimal import Decimal
from urllib.parse import parse_qs, urlparse

import pytest
from sqlalchemy import event, func, select

from app.auth.models import Role
from app.auth.security import utc_now
from app.config import get_settings
from app.fic import sync as sync_module
from app.fic.client import FicError
from app.fic.models import (
    Counterparty,
    Document,
    DocumentLine,
    FicConnection,
    OAuthState,
    SyncRun,
)
from app.fic.routes import get_fic_client_factory
from tests.fake_fic import COMPANY_ID, FakeFic, issued_invoice
from tests.helpers import create_user, log_in


@pytest.fixture
def fic(client, monkeypatch) -> FakeFic:
    """FIC configured and faked: the app's calls go to the fake FIC."""
    monkeypatch.setenv("FIC_CLIENT_ID", "id-di-prova")
    monkeypatch.setenv("FIC_CLIENT_SECRET", "segreto-di-prova")
    get_settings.cache_clear()
    fake = FakeFic()
    client.app.dependency_overrides[get_fic_client_factory] = lambda: fake.client
    return fake


def log_in_as(client, db, role=Role.ADMIN):
    _, secret = create_user(db, f"{role.value}@esempio.it", role)
    log_in(client, f"{role.value}@esempio.it", secret)


def connect(client, db) -> None:
    """Goes all the way round: starting the connection and coming back from FIC."""
    url = client.post("/api/integrations/fic/connect").json()["authorization_url"]
    state = parse_qs(urlparse(url).query)["state"][0]
    response = client.get(
        "/api/integrations/fic/callback",
        params={"code": "codice-monouso", "state": state},
        follow_redirects=False,
    )
    assert response.headers["location"] == "/integrazioni?fic=collegato"


def sync(client, year=2026) -> dict:
    """Starts the sync and reads its result. The test client waits for the
    background work to finish before returning the response.
    """
    started = client.post("/api/integrations/fic/sync", json={"year": year})
    assert started.status_code == 202, started.text
    assert started.json()["status"] == "running"
    return client.get("/api/integrations/fic").json()["last_sync"]


# --- Connection
# ------------------------------------------------------------------


def test_without_configuration_the_status_says_so(client, db):
    log_in_as(client, db)
    status = client.get("/api/integrations/fic").json()
    assert status["configured"] is False
    assert status["connected"] is False
    assert client.post("/api/integrations/fic/connect").status_code == 400


def test_connection_start_goes_to_fic_with_minimal_scopes(client, db, fic):
    log_in_as(client, db)
    url = urlparse(client.post("/api/integrations/fic/connect").json()["authorization_url"])
    query = parse_qs(url.query)

    assert url.netloc == "api-v2.fattureincloud.it"
    assert query["client_id"] == ["id-di-prova"]
    assert "issued_documents.proformas:a" in query["scope"][0]
    # No write permission on real invoices.
    assert "issued_documents.invoices:a" not in query["scope"][0]
    # The database only holds the hash of the state, not the state.
    assert db.scalar(select(OAuthState)).id != query["state"][0]


def test_return_from_fic_stores_encrypted_tokens(client, db, fic):
    log_in_as(client, db)
    connect(client, db)

    saved = db.scalar(select(FicConnection))
    assert saved.company_id == COMPANY_ID
    assert "access-" not in saved.access_token_encrypted
    assert "refresh-" not in saved.refresh_token_encrypted
    status = client.get("/api/integrations/fic").json()
    assert status["connected"] is True
    assert status["company_name"] == "EyesOn Srl"


def test_fake_or_reused_state_is_rejected(client, db, fic):
    log_in_as(client, db)
    url = client.post("/api/integrations/fic/connect").json()["authorization_url"]
    state = parse_qs(urlparse(url).query)["state"][0]

    fake = client.get(
        "/api/integrations/fic/callback",
        params={"code": "x", "state": "inventato"},
        follow_redirects=False,
    )
    assert fake.headers["location"] == "/integrazioni?fic=errore"

    ok = client.get(
        "/api/integrations/fic/callback",
        params={"code": "x", "state": state},
        follow_redirects=False,
    )
    again = client.get(
        "/api/integrations/fic/callback",
        params={"code": "x", "state": state},
        follow_redirects=False,
    )
    assert ok.headers["location"] == "/integrazioni?fic=collegato"
    assert again.headers["location"] == "/integrazioni?fic=errore"


def test_only_the_admin_connects_fic(client, db, fic):
    log_in_as(client, db, Role.AMMINISTRAZIONE)
    assert client.post("/api/integrations/fic/connect").status_code == 403


# --- Sync
# ------------------------------------------------------------------------


def test_sync_imports_sales_purchases_and_lines(client, db, fic):
    log_in_as(client, db)
    connect(client, db)

    run = sync(client)
    assert run["status"] == "ok"
    assert run["documents"] == 4

    credit_note = db.scalar(select(Document).where(Document.fic_id == 103))
    assert credit_note.amount_net == Decimal("-200.00")
    assert credit_note.number == "103/A"
    expense = db.scalar(select(Document).where(Document.fic_id == 201))
    assert expense.counterparty.is_supplier is True
    assert expense.number == "FT-9"
    assert expense.category == "Locazione Esempio"
    assert db.scalar(select(func.count(DocumentLine.id))) == 4


def test_syncing_twice_does_not_duplicate(client, db, fic):
    log_in_as(client, db)
    connect(client, db)
    sync(client)
    sync(client)

    assert db.scalar(select(func.count(Document.id))) == 4
    assert db.scalar(select(func.count(DocumentLine.id))) == 4
    # The same client on three invoices is a single counterpart.
    assert db.scalar(select(func.count(Counterparty.id))) == 2


def test_sync_walks_through_every_page(client, db, fic):
    fic.page_size = 1
    log_in_as(client, db)
    connect(client, db)
    assert sync(client)["documents"] == 4
    invoice_pages = [c for c in fic.calls if c[2].get("type") == ["invoice"]]
    assert len(invoice_pages) == 2


def _document_queries(db, action) -> int:
    """How many times the code looks up documents in the database during action()."""
    seen: list[str] = []

    def record(conn, cursor, statement, *args):
        if statement.lstrip().upper().startswith("SELECT") and "FROM documents" in statement:
            seen.append(statement)

    engine = db.get_bind().engine
    event.listen(engine, "before_cursor_execute", record)
    try:
        action()
    finally:
        event.remove(engine, "before_cursor_execute", record)
    return len(seen)


def test_sync_looks_up_documents_one_block_at_a_time(client, db, fic):
    # With a remote database the number of round trips matters. 250 invoices
    # from the same client must cost three lookups (one per block of 100), not
    # 250, and give a single client.
    fic.documents[("issued_documents", "invoice")] = [issued_invoice(1000 + n) for n in range(250)]
    log_in_as(client, db)
    connect(client, db)

    queries = _document_queries(db, lambda: sync(client))

    assert db.scalar(select(func.count(Document.id))) == 252
    assert db.scalar(select(func.count(Counterparty.id))) == 2
    # 3 blocks of invoices + 1 of credit notes + 1 of expenses, plus the reads
    # done afterwards (attribution to centers, e-invoices, status).
    assert queries < 20


def test_clients_without_id_are_recognised_by_name(client, db, fic):
    occasional = {"name": "Cliente Occasionale", "vat_number": None}
    fic.documents[("issued_documents", "invoice")] = [
        {**issued_invoice(301), "entity": occasional},
        {**issued_invoice(302), "entity": occasional},
    ]
    log_in_as(client, db)
    connect(client, db)
    sync(client)
    sync(client)

    names = db.scalars(select(Counterparty.name).where(Counterparty.fic_id.is_(None))).all()
    assert names == ["Cliente Occasionale"]


def test_expired_token_renews_itself(client, db, fic):
    log_in_as(client, db)
    connect(client, db)
    saved = db.scalar(select(FicConnection))
    saved.expires_at = utc_now() - timedelta(minutes=1)
    db.commit()

    assert sync(client)["status"] == "ok"
    refreshes = [c for c in fic.calls if c[1] == "/oauth/token"]
    assert len(refreshes) == 2  # the first code exchange and the refresh


def test_too_many_requests_waits_and_retries(client, db, fic):
    log_in_as(client, db)
    connect(client, db)
    fic.rate_limited_once = True
    assert sync(client)["status"] == "ok"


def test_fic_error_is_recorded_without_half_written_data(client, db, fic):
    log_in_as(client, db)
    connect(client, db)
    fic.failing.add("received_documents")

    run = sync(client)
    assert run["status"] == "error"
    assert "500" in run["error"]
    # The issued invoices read before the failure are not left half written.
    assert db.scalar(select(func.count(Document.id))) == 0


def test_sync_without_connection(client, db, fic):
    log_in_as(client, db)
    run = sync(client)
    assert run["status"] == "error"
    assert "non è collegato" in run["error"]


# --- Document list
# ---------------------------------------------------------------


def test_document_list_with_filters_and_totals(client, db, fic):
    log_in_as(client, db)
    connect(client, db)
    sync(client)

    issued = client.get("/api/documents", params={"year": 2026, "direction": "issued"}).json()
    assert issued["total_count"] == 3
    # 1000 + 500 - 200 (credit note)
    assert Decimal(issued["total_net"]) == Decimal("1300.00")

    found = client.get("/api/documents", params={"year": 2026, "search": "centro commerciale"})
    assert found.json()["total_count"] == 1
    assert client.get("/api/documents", params={"year": 2025}).json()["total_count"] == 0


def test_operator_role_cannot_see_the_invoices(client, db, fic):
    log_in_as(client, db, Role.OPERATORE)
    assert client.get("/api/documents", params={"year": 2026}).status_code == 403


def test_client_refuses_any_document_that_is_not_a_proforma(fic):
    # Hard rule: never invoices on FIC. The refusal happens before the network.
    client = fic.client()
    for doc_type in ("invoice", "credit_note", "receipt", None):
        with pytest.raises(FicError, match="solo proforma"):
            client.create_proforma("token", 1, {"type": doc_type})
    assert not [call for call in fic.calls if call[0] == "POST"]


def test_one_sync_at_a_time(client, db, fic):
    log_in_as(client, db)
    connect(client, db)
    db.add(SyncRun(year=2026, status="running"))
    db.commit()
    response = client.post("/api/integrations/fic/sync", json={"year": 2026})
    assert response.status_code == 409


def test_sync_stuck_for_hours_does_not_block(client, db, fic):
    log_in_as(client, db)
    connect(client, db)
    stuck = SyncRun(year=2025, status="running", started_at=utc_now() - timedelta(hours=2))
    db.add(stuck)
    db.commit()

    assert sync(client)["status"] == "ok"
    db.refresh(stuck)
    assert stuck.status == "error"
    assert "Interrotta" in stuck.error


def test_interrupted_imports_are_closed_at_startup(db):
    # The backend restarted in the middle of an import. Without waiting 30
    # minutes.
    recent = SyncRun(year=2024, status="running", started_at=utc_now() - timedelta(minutes=3))
    done = SyncRun(year=2025, status="ok", started_at=utc_now() - timedelta(hours=1))
    db.add_all([recent, done])
    db.commit()
    assert sync_module.is_running(db)

    assert sync_module.close_interrupted_runs(db) == 1

    assert (recent.status, done.status) == ("error", "ok")
    assert "Interrotta" in recent.error
    assert not sync_module.is_running(db)


def test_import_stuck_for_hours_does_not_count_as_running(db):
    # Otherwise update.sh would postpone the update forever.
    db.add(SyncRun(year=2024, status="running", started_at=utc_now() - timedelta(hours=2)))
    db.commit()
    assert not sync_module.is_running(db)
