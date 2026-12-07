"""E-signature with YouSign (ADR-0010): sending, cancelling, webhooks."""

import hashlib
import hmac
import json

import httpx2
import pytest
from sqlalchemy import select

from app.audit import AuditEntry
from app.auth.models import Role
from app.config import get_settings
from app.signature.routes import get_yousign_factory, page_count
from app.signature.yousign import YousignClient, verify_webhook
from tests.helpers import create_user, log_in
from tests.test_contracts import contract_body, new_center

WEBHOOK_SECRET = "segreto-webhook-di-prova"  # gitleaks:allow
SIGNED_PDF = b"%PDF-1.4 contratto firmato"


class FakeYousign:
    """Answers like the YouSign v3 API and records the calls it receives."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, str]] = []
        self.signer: dict | None = None
        self.down = False
        self.requests = 0
        # The "detail" to answer 400 with on activation (e.g. the sandbox).
        self.activate_error: str | None = None

    def handler(self, request: httpx2.Request) -> httpx2.Response:
        if self.down:
            return httpx2.Response(503)
        path = request.url.path.removeprefix("/v3")
        self.calls.append((request.method, path))
        if path == "/signature_requests":
            self.requests += 1
            return httpx2.Response(201, json={"id": f"sr-{self.requests}", "status": "draft"})
        if path.endswith("/documents"):
            return httpx2.Response(201, json={"id": "doc-1"})
        if path.endswith("/signers"):
            self.signer = json.loads(request.content)
            return httpx2.Response(201, json={"id": "signer-1"})
        if path.endswith("/activate") and self.activate_error:
            return httpx2.Response(400, json={"detail": self.activate_error})
        if request.method == "DELETE":
            return httpx2.Response(204)
        if path.endswith("/activate") or path.endswith("/cancel"):
            return httpx2.Response(201, json={"id": "sr-1"})
        if path.endswith("/documents/download"):
            return httpx2.Response(200, content=SIGNED_PDF)
        return httpx2.Response(404)

    def client(self) -> YousignClient:
        return YousignClient("chiave", True, transport=httpx2.MockTransport(self.handler))


@pytest.fixture
def yousign(client, monkeypatch):
    monkeypatch.setenv("YOUSIGN_API_KEY", "chiave-di-prova")
    monkeypatch.setenv("YOUSIGN_WEBHOOK_SECRET", WEBHOOK_SECRET)
    get_settings.cache_clear()
    fake = FakeYousign()
    client.app.dependency_overrides[get_yousign_factory] = lambda: fake.client
    return fake


@pytest.fixture
def contract(client, db):
    _, secret = create_user(db, "amm@esempio.it", Role.AMMINISTRAZIONE)
    log_in(client, "amm@esempio.it", secret)
    center = new_center(client)
    return client.post("/api/contracts", json=contract_body(center["id"])).json()


def send(client, contract_id, **changes):
    body = {"signer_first_name": "Mario", "signer_last_name": "Rossi", **changes}
    return client.post(f"/api/contracts/{contract_id}/signature", json=body)


def webhook(client, event_name, request_id="sr-1", secret=WEBHOOK_SECRET, signature=None):
    body = json.dumps(
        {"event_name": event_name, "data": {"signature_request": {"id": request_id}}}
    ).encode()
    if signature is None:
        signature = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    # No Origin: it is a server calling, not a browser.
    return client.post(
        "/api/webhooks/yousign",
        content=body,
        headers={
            "Content-Type": "application/json",
            "X-Yousign-Signature-256": signature,
            "Origin": "",
        },
    )


def contract_status(client, contract_id):
    return client.get(f"/api/contracts/{contract_id}").json()["status"]


def test_send_for_signature(client, contract, yousign):
    response = send(client, contract["id"])
    assert response.status_code == 201
    assert response.json()["status"] == "inviata"
    assert [c[1] for c in yousign.calls] == [
        "/signature_requests",
        "/signature_requests/sr-1/documents",
        "/signature_requests/sr-1/signers",
        "/signature_requests/sr-1/activate",
    ]
    # Without an email in the request, the contract's one is used.
    assert yousign.signer["info"]["email"] == contract["operator_email"]
    assert yousign.signer["fields"][0]["document_id"] == "doc-1"
    # Sent: the contract is locked until it comes back signed or declined.
    assert contract_status(client, contract["id"]) == "da_firmare"
    assert send(client, contract["id"]).status_code == 409


def test_without_configuration_nothing_is_sent(client, contract):
    response = send(client, contract["id"])
    assert response.status_code == 400
    assert "YOUSIGN_API_KEY" in response.json()["detail"]


def test_yousign_unreachable(client, contract, yousign):
    yousign.down = True
    assert send(client, contract["id"]).status_code == 502
    # No half-written trace: the contract stays a draft.
    assert contract_status(client, contract["id"]) == "bozza"
    assert client.get(f"/api/contracts/{contract['id']}/signature").json() is None


def test_invalid_email_is_rejected(client, contract, yousign):
    assert send(client, contract["id"], signer_email="non-una-email").status_code == 422


def test_signed_webhook_stores_the_pdf(client, contract, yousign):
    send(client, contract["id"])
    assert webhook(client, "signature_request.done").json() == {"result": "ok"}
    assert contract_status(client, contract["id"]) == "firmato"
    state = client.get(f"/api/contracts/{contract['id']}/signature").json()
    assert state["status"] == "firmata"
    assert state["has_signed_pdf"]
    pdf = client.get(f"/api/contracts/{contract['id']}/signed-pdf")
    assert pdf.content == SIGNED_PDF
    assert pdf.headers["content-type"] == "application/pdf"


def test_declined_webhook_goes_back_to_draft(client, contract, yousign):
    send(client, contract["id"])
    webhook(client, "signature_request.declined")
    assert contract_status(client, contract["id"]) == "bozza"
    assert client.get(f"/api/contracts/{contract['id']}/signature").json()["status"] == "rifiutata"
    # It can be sent again.
    assert send(client, contract["id"]).status_code == 201


def test_webhook_with_wrong_signature_is_rejected(client, contract, yousign):
    send(client, contract["id"])
    assert webhook(client, "signature_request.done", secret="altro").status_code == 401
    assert webhook(client, "signature_request.done", signature="").status_code == 401
    assert contract_status(client, contract["id"]) == "da_firmare"


def test_webhook_too_large_is_rejected(client, contract, yousign):
    response = client.post(
        "/api/webhooks/yousign", content=b"x" * (65 * 1024), headers={"Origin": ""}
    )
    assert response.status_code == 413


def test_webhook_without_configured_secret_is_rejected(client, contract):
    # Without a secret there is no way to verify: everything is rejected.
    assert webhook(client, "signature_request.done").status_code == 401


def test_intermediate_and_unknown_webhook_events_are_ignored(client, contract, yousign):
    send(client, contract["id"])
    assert webhook(client, "signer.link_opened").json() == {"result": "ignorato"}
    assert webhook(client, "signature_request.done", "sr-altrui").json() == {"result": "ignorato"}
    assert contract_status(client, contract["id"]) == "da_firmare"


def test_repeated_webhook_changes_nothing(client, contract, yousign):
    send(client, contract["id"])
    webhook(client, "signature_request.done")
    # YouSign may send the same event again: the second must redo nothing.
    assert webhook(client, "signature_request.declined").json() == {"result": "ignorato"}
    assert contract_status(client, contract["id"]) == "firmato"


def test_cancellation(client, db, contract, yousign):
    send(client, contract["id"])
    response = client.post(f"/api/contracts/{contract['id']}/signature/cancel")
    assert response.json()["status"] == "annullata"
    assert yousign.calls[-1] == ("POST", "/signature_requests/sr-1/cancel")
    assert contract_status(client, contract["id"]) == "bozza"
    assert client.post(f"/api/contracts/{contract['id']}/signature/cancel").status_code == 409
    actions = db.scalars(select(AuditEntry.action)).all()
    assert {"signature_sent", "signature_canceled"} <= set(actions)


def test_contract_out_for_signature_cannot_be_cancelled_by_hand(client, contract, yousign):
    send(client, contract["id"])
    response = client.post(f"/api/contracts/{contract['id']}/status", json={"status": "annullato"})
    assert response.status_code == 409
    assert contract_status(client, contract["id"]) == "da_firmare"


def test_operator_role_cannot_send(client, db, contract, yousign):
    _, secret = create_user(db, "op@esempio.it", Role.OPERATORE)
    log_in(client, "op@esempio.it", secret)
    assert send(client, contract["id"]).status_code == 403
    assert client.get(f"/api/contracts/{contract['id']}/signed-pdf").status_code == 403


def test_sending_requires_origin(client, contract, yousign):
    # The Origin check exemption only applies to /api/webhooks/.
    response = client.post(
        f"/api/contracts/{contract['id']}/signature",
        json={"signer_first_name": "M", "signer_last_name": "R"},
        headers={"Origin": "https://sito-cattivo.example"},
    )
    assert response.status_code == 403


def test_verify_webhook():
    body = b'{"a":1}'
    good = "sha256=" + hmac.new(b"s", body, hashlib.sha256).hexdigest()
    assert verify_webhook(body, good, "s")
    assert not verify_webhook(body + b" ", good, "s")
    assert not verify_webhook(body, None, "s")
    assert not verify_webhook(body, good, "")


def test_page_count():
    assert page_count(b"<< /Type /Pages /Count 2 >> /Type /Page /Type /Page") == 2
    assert page_count(b"niente") == 1


def test_sandbox_error_explained_and_draft_deleted(client, contract, yousign):
    # The sandbox only activates signers from the YouSign account. The message
    # comes back in Italian and no half-made draft is left on YouSign.
    yousign.activate_error = (
        "In sandbox mode, the recipient email must belong to your organization. "
        "Contact support to remove this limitation."
    )
    response = send(client, contract["id"])
    assert response.status_code == 502
    assert "sandbox" in response.json()["detail"] and "la tua" in response.json()["detail"]
    assert ("DELETE", "/signature_requests/sr-1") in yousign.calls
    assert contract_status(client, contract["id"]) == "bozza"


def test_other_yousign_errors_with_the_reason(client, contract, yousign):
    yousign.activate_error = "Signer field is out of page"
    detail = send(client, contract["id"]).json()["detail"]
    assert detail == "YouSign ha risposto con un errore (400): Signer field is out of page"
