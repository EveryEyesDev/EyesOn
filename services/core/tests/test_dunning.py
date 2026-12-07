"""Payment reminders by email through Resend (ADR-0011). Resend is faked: no
email actually leaves, the tests check what it would be asked to send.
"""

import json
from datetime import date, timedelta
from decimal import Decimal

import httpx2
import pytest

from app.auth.models import Role
from app.config import get_settings
from app.dunning.models import DunningEmail, DunningTemplate
from app.dunning.resend import ResendClient
from app.dunning.routes import resend_client
from app.fic.models import Counterparty, Direction, Document, DocumentLine
from tests.helpers import create_user, log_in

LATE = date.today() - timedelta(days=12)


class FakeResend:
    def __init__(self, status: int = 200) -> None:
        self.status = status
        self.requests: list[httpx2.Request] = []

    def client(self) -> ResendClient:
        return ResendClient("re_prova", transport=httpx2.MockTransport(self.handle))

    def handle(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(request)
        if self.status >= 400:
            return httpx2.Response(self.status, json={"message": "The domain is not verified"})
        return httpx2.Response(200, json={"id": f"email-{len(self.requests)}"})


@pytest.fixture
def resend(client, monkeypatch) -> FakeResend:
    monkeypatch.setenv("RESEND_API_KEY", "re_prova")
    monkeypatch.setenv("DUNNING_SENDER", "EyesOn <amministrazione@esempio.it>")
    monkeypatch.setenv("DUNNING_REPLY_TO", "amministrazione@esempio.it")
    get_settings.cache_clear()
    fake = FakeResend()
    client.app.dependency_overrides[resend_client] = fake.client
    return fake


@pytest.fixture
def invoice(client, db) -> Document:
    _, secret = create_user(db, "amm@esempio.it", Role.AMMINISTRAZIONE)
    log_in(client, "amm@esempio.it", secret)
    party = Counterparty(name="Gelateria Aurora Srl", fic_id=1, email="pec@aurora.example")
    doc = Document(
        fic_id=1,
        direction=Direction.ISSUED,
        doc_type="invoice",
        number="12/A",
        document_date=LATE - timedelta(days=30),
        due_date=LATE,
        counterparty=party,
        amount_net=Decimal("1000"),
        amount_vat=Decimal("220"),
        amount_gross=Decimal("1220"),
        lines=[DocumentLine(position=0, description="Spazio", quantity=1, net_amount=1000)],
    )
    # Not overdue yet: it does not go into the reminders.
    future = Document(
        fic_id=2,
        direction=Direction.ISSUED,
        doc_type="invoice",
        number="13/A",
        document_date=date.today(),
        due_date=date.today() + timedelta(days=10),
        counterparty=party,
        amount_net=Decimal("100"),
        amount_vat=Decimal("0"),
        amount_gross=Decimal("100"),
    )
    db.add_all([doc, future])
    db.commit()
    return doc


def test_overdue_preview_and_send(client, db, resend, invoice):
    overview = client.get("/api/dunning").json()
    assert overview["configured"] is True
    [item] = overview["items"]
    assert (item["number"], item["overdue_days"], item["email"]) == (
        "12/A",
        12,
        "pec@aurora.example",
    )
    assert item["sent_count"] == 0

    template = db.query(DunningTemplate).filter_by(name="Primo sollecito").one()
    draft = client.post(
        "/api/dunning/preview", json={"item": item["key"], "template_id": template.id}
    ).json()
    assert draft["to"] == "pec@aurora.example"
    assert (
        draft["subject"]
        == f"Promemoria di pagamento - fattura n. 12/A del {invoice.document_date:%d/%m/%Y}"
    )
    assert "Gentile Gelateria Aurora Srl" in draft["body"]
    assert "1.220,00 €" in draft["body"]

    sent = client.post(
        "/api/dunning/send",
        json={
            "item": item["key"],
            "to": "amministrazione@aurora.example",
            # A newline in the subject does not add headers.
            "subject": "Sollecito\nBcc: altro@esempio.it",
            "body": draft["body"] + "\n\n<script>alert(1)</script>",
            "template_id": template.id,
        },
    )
    assert sent.status_code == 201, sent.text
    [request] = resend.requests
    assert request.headers["Authorization"] == "Bearer re_prova"
    assert request.headers["Idempotency-Key"].startswith("sollecito-")
    payload = json.loads(request.content)
    assert payload["from"] == "EyesOn <amministrazione@esempio.it>"
    assert payload["to"] == ["amministrazione@aurora.example"]
    assert payload["reply_to"] == ["amministrazione@esempio.it"]
    assert payload["subject"] == "Sollecito Bcc: altro@esempio.it"
    # The user's text in the HTML is escaped.
    assert "<script>" not in payload["html"]
    assert "&lt;script&gt;" in payload["html"]

    # History, email remembered for the operator, count.
    record = db.query(DunningEmail).one()
    assert (record.provider_id, record.to_email) == ("email-1", "amministrazione@aurora.example")
    db.refresh(invoice.counterparty)
    assert invoice.counterparty.dunning_email == "amministrazione@aurora.example"
    [item] = client.get("/api/dunning").json()["items"]
    assert (item["sent_count"], item["email"]) == (1, "amministrazione@aurora.example")
    history = client.get("/api/dunning/history", params={"item": item["key"]}).json()
    assert (history[0]["sent_by"], history[0]["subject"]) == (
        "Mario Rossi",
        "Sollecito Bcc: altro@esempio.it",
    )


def test_send_rejected(client, db, resend, invoice):
    key = f"fattura:{invoice.id}"
    body = {"item": key, "subject": "Sollecito", "body": "Testo"}
    # Several hidden recipients in a single field: rejected.
    for wrong in ["a@b.it, c@d.it", "a@b.it;c@d.it", "Nome <a@b.it>", "senza-chiocciola"]:
        assert client.post("/api/dunning/send", json={**body, "to": wrong}).status_code == 422

    # Resend refuses: a clear message, nothing in the history.
    resend.status = 403
    refused = client.post("/api/dunning/send", json={**body, "to": "a@b.it"})
    assert refused.status_code == 502
    assert "dominio" in refused.json()["detail"]
    assert db.query(DunningEmail).count() == 0

    # An item that is not a receivable.
    resend.status = 200
    missing = client.post("/api/dunning/send", json={**body, "item": "fattura:999", "to": "a@b.it"})
    assert missing.status_code == 404


def test_without_resend_configured(client, invoice):
    overview = client.get("/api/dunning").json()
    assert overview["configured"] is False
    response = client.post(
        "/api/dunning/send",
        json={"item": f"fattura:{invoice.id}", "to": "a@b.it", "subject": "S", "body": "T"},
    )
    assert response.status_code == 503


def test_templates(client, db, invoice):
    created = client.post(
        "/api/dunning/templates",
        json={"name": "Cortese", "subject": "Ciao {operatore}", "body": "{0.__class__} {residuo}"},
    )
    assert created.status_code == 201
    template = created.json()
    again = client.post(
        "/api/dunning/templates", json={"name": "Cortese", "subject": "x", "body": "y"}
    )
    assert again.status_code == 409
    draft = client.post(
        "/api/dunning/preview",
        json={"item": f"fattura:{invoice.id}", "template_id": template["id"]},
    ).json()
    # Unknown placeholders stay as they are: no access to the program.
    assert draft["body"] == "{0.__class__} 1.220,00 €"
    assert draft["subject"] == "Ciao Gelateria Aurora Srl"

    updated = client.put(
        f"/api/dunning/templates/{template['id']}",
        json={"name": "Cortese", "subject": "Nuovo", "body": "Testo"},
    )
    assert updated.json()["subject"] == "Nuovo"
    assert client.delete(f"/api/dunning/templates/{template['id']}").status_code == 204
    names = [t["name"] for t in client.get("/api/dunning/templates").json()]
    assert names == ["Primo sollecito", "Secondo sollecito"]


def test_operator_role_cannot_see_the_reminders(client, db):
    _, secret = create_user(db, "op@esempio.it", Role.OPERATORE)
    log_in(client, "op@esempio.it", secret)
    assert client.get("/api/dunning").status_code == 403


# --- Automatic sending (ADR-0011)
# ------------------------------------------------


def _bank_movement(db, day: date, n: int = 1) -> None:
    """A bank statement movement: it tells up to which day the statement goes."""
    from app.bank.models import BankImport, BankMovement

    upload = BankImport(filename=f"estratto-{n}.csv")
    db.add(upload)
    db.flush()
    db.add(
        BankMovement(
            import_id=upload.id,
            booking_date=day,
            amount=Decimal("10"),
            description="Commissioni",
            fingerprint=f"prova-{n}",
        )
    )
    db.commit()


def _auto(db, fake: FakeResend, today: date):
    from app.dunning import service

    client = fake.client()
    try:
        return service.send_automatic(
            db, client, today, sender="EyesOn <amministrazione@esempio.it>", reply_to=None
        )
    finally:
        client.close()


def test_automatic_sending(client, db, resend, invoice):
    # Off until switched on: no next sending date.
    overview = client.get("/api/dunning").json()
    assert overview["auto"] == {
        "auto_enabled": False,
        "first_after_days": 7,
        "repeat_after_days": 15,
    }
    assert overview["items"][0]["auto_next"] is None
    assert _auto(db, resend, date.today()).paused == "invio automatico spento"

    saved = client.put(
        "/api/dunning/settings",
        json={"auto_enabled": True, "first_after_days": 7, "repeat_after_days": 15},
    )
    assert saved.status_code == 200, saved.text
    # Without a bank statement it stops: it might chase someone who already
    # paid.
    overview = client.get("/api/dunning").json()
    assert "estratto conto" in overview["auto_paused"]
    report = _auto(db, resend, date.today())
    assert ("estratto conto" in report.paused, report.sent, resend.requests) == (True, 0, [])

    # With yesterday's bank statement the first reminder goes out (12 days
    # late).
    _bank_movement(db, date.today() - timedelta(days=1))
    [item] = client.get("/api/dunning").json()["items"]
    assert item["auto_next"] == date.today().isoformat()
    report = _auto(db, resend, date.today())
    assert (report.paused, report.sent) == (None, 1)
    [request] = resend.requests
    assert request.headers["Idempotency-Key"] == f"sollecito-auto-{item['key']}-1"
    payload = json.loads(request.content)
    assert payload["to"] == ["pec@aurora.example"]
    assert payload["subject"].startswith("Promemoria di pagamento")
    record = db.query(DunningEmail).one()
    assert (record.automatic, record.sent_by_id) == (True, None)
    history = client.get("/api/dunning/history").json()
    assert (history[0]["automatic"], history[0]["sent_by"]) == (True, None)

    # It does not run again the same day; the second one comes 15 days after
    # the first.
    assert _auto(db, resend, date.today()).sent == 0
    [item] = client.get("/api/dunning").json()["items"]
    assert item["auto_next"] == (date.today() + timedelta(days=15)).isoformat()
    later = date.today() + timedelta(days=15)
    _bank_movement(db, later - timedelta(days=1), 2)
    assert _auto(db, resend, later).sent == 1
    second = json.loads(resend.requests[-1].content)
    assert second["subject"].startswith("Secondo sollecito di pagamento")

    # After two reminders the server sends nothing more: by hand only.
    much_later = later + timedelta(days=30)
    _bank_movement(db, much_later, 3)
    _auto(db, resend, much_later)
    # (Meanwhile 13/A is overdue too, and gets its first.)
    assert db.query(DunningEmail).filter_by(item_key=item["key"], automatic=True).count() == 2


def test_automatic_sending_without_email(client, db, resend, invoice):
    invoice.counterparty.email = None
    db.commit()
    client.put(
        "/api/dunning/settings",
        json={"auto_enabled": True, "first_after_days": 3, "repeat_after_days": 10},
    )
    _bank_movement(db, date.today())
    [item] = client.get("/api/dunning").json()["items"]
    assert (item["email"], item["auto_next"]) == (None, None)
    report = _auto(db, resend, date.today())
    assert (report.sent, report.without_email, resend.requests) == (0, 1, [])


def test_automatic_settings_are_validated(client, db, invoice):
    # Days outside the range: rejected.
    bad = client.put(
        "/api/dunning/settings",
        json={"auto_enabled": True, "first_after_days": 0, "repeat_after_days": 15},
    )
    assert bad.status_code == 422
    # The operator role cannot switch it on.
    _, secret = create_user(db, "op@esempio.it", Role.OPERATORE)
    client.cookies.clear()
    log_in(client, "op@esempio.it", secret)
    denied = client.put(
        "/api/dunning/settings",
        json={"auto_enabled": True, "first_after_days": 7, "repeat_after_days": 15},
    )
    assert denied.status_code == 403
