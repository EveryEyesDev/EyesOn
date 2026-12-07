"""Choosing which notifications to receive, and the alerts sent right away (ADR-0012)."""

import base64
import time
from datetime import date, timedelta
from decimal import Decimal

import pyotp
import pytest
from fastapi.testclient import TestClient

from app.auth.models import Role
from app.config import get_settings
from app.notifications import push, service
from app.proforma.models import Proforma, ProformaStatus
from tests.helpers import ORIGIN, PASSWORD, create_user, log_in
from tests.test_contracts import contract_body, new_center
from tests.test_notifications import FakeBrowser, FakePushService


@pytest.fixture
def configured(monkeypatch):
    monkeypatch.setenv("VAPID_PRIVATE_KEY", push.new_private_key())
    monkeypatch.setenv("VAPID_SUBJECT", "mailto:tests@eyeson.test")
    get_settings.cache_clear()


@pytest.fixture
def push_service() -> FakePushService:
    """The fake push service for the morning alerts (send_daily)."""
    return FakePushService()


@pytest.fixture
def events(monkeypatch) -> FakePushService:
    """The fake push service for the alerts sent right away too."""
    fake = FakePushService()
    monkeypatch.setattr(service, "EVENT_HTTP", fake.client)
    return fake


def next_code(secret: str) -> str:
    """The code of the next 30 seconds: the one from the first login is not
    valid twice, the next one is (one step ahead is accepted).
    """
    return pyotp.TOTP(secret).at(time.time() + 30)


def can_read(browser: FakeBrowser, content: bytes) -> bool:
    """Was the message encrypted for this browser?"""
    try:
        browser.read(content)
    except Exception:
        return False
    return True


def subscribe(client: TestClient) -> FakeBrowser:
    browser = FakeBrowser()
    endpoint = f"https://fcm.googleapis.com/fcm/send/{id(browser)}"
    response = client.post("/api/notifications/subscriptions", json=browser.subscription(endpoint))
    assert response.status_code == 204
    return browser


def login(client, db, email, role=Role.AMMINISTRAZIONE) -> TestClient:
    _, secret = create_user(db, email, role)
    other = TestClient(client.app, base_url=ORIGIN, headers={"Origin": ORIGIN})
    log_in(other, email, secret)
    return other


def test_choices_per_role_are_saved(client, db, configured):
    staff = login(client, db, "amm@esempio.it")
    operator = login(client, db, "op@esempio.it", Role.OPERATORE)

    kinds = {p["kind"]: p for p in staff.get("/api/notifications/preferences").json()}
    assert len(kinds) == 8 and all(p["enabled"] for p in kinds.values())
    assert {p["kind"] for p in operator.get("/api/notifications/preferences").json()} == {
        "promemoria",
        "spot_scadenza",
        "nuovo_accesso",
    }

    assert (
        staff.put(
            "/api/notifications/preferences/spot_scadenza", json={"enabled": False}
        ).status_code
        == 204
    )
    kinds = {p["kind"]: p for p in staff.get("/api/notifications/preferences").json()}
    assert kinds["spot_scadenza"]["enabled"] is False
    # Unknown types or types of another role: as if they did not exist.
    assert (
        staff.put("/api/notifications/preferences/inventato", json={"enabled": False}).status_code
        == 404
    )
    bad = operator.put("/api/notifications/preferences/proforma_pagato", json={"enabled": True})
    assert bad.status_code == 404


def test_morning_alerts_respect_the_choices(client, db, configured, push_service):
    staff = login(client, db, "amm@esempio.it")
    subscribe(staff)
    center = new_center(staff)
    today = date.today()
    staff.post(
        "/api/contracts",
        json=contract_body(
            center["id"],
            kind="spot",
            start_date=str(today - timedelta(days=20)),
            end_date=str(today + timedelta(days=3)),
        ),
    )
    staff.put("/api/notifications/preferences/spot_scadenza", json={"enabled": False})
    assert service.send_daily(db, push_service.client(), today).sent == 0


def test_overdue_proformas_in_the_morning(client, db, configured, push_service):
    staff = login(client, db, "amm@esempio.it")
    browser = subscribe(staff)
    center = new_center(staff)
    contract = staff.post("/api/contracts", json=contract_body(center["id"])).json()
    proforma_id = staff.post(f"/api/contracts/{contract['id']}/proforma", json={}).json()[0]["id"]
    proforma = db.get(Proforma, proforma_id)
    proforma.status = ProformaStatus.EMESSO
    proforma.due_date = date.today() - timedelta(days=5)
    proforma.amount_gross = Decimal("1220.00")
    db.commit()

    service.send_daily(db, push_service.client(), date.today())
    messages = [browser.read(r.content) for r in push_service.requests]
    overdue = next(m for m in messages if m["title"] == "Proforma scaduti")
    assert overdue["body"] == "1 proforma scaduto e non pagato, in tutto 1.220,00 €."


def test_new_login_alerts_the_users_devices(client, db, configured, events):
    user, secret = create_user(db, "amm@esempio.it")
    log_in(client, user.email, secret)
    browser = subscribe(client)

    other = TestClient(
        client.app,
        base_url=ORIGIN,
        headers={"Origin": ORIGIN, "User-Agent": "Mozilla/5.0 (Windows NT 10.0) Chrome/131.0"},
    )
    other.post("/api/auth/login", json={"email": user.email, "password": PASSWORD})
    response = other.post("/api/auth/2fa/verify", json={"code": next_code(secret)})
    assert response.status_code == 204, response.text

    message = browser.read(events.requests[0].content)
    assert message["title"] == "Nuovo accesso"
    assert message["body"].startswith("Chrome su Windows è entrato")
    assert message["url"] == "/dispositivi"


def test_new_login_alert_switched_off(client, db, configured, events):
    user, secret = create_user(db, "amm@esempio.it")
    log_in(client, user.email, secret)
    subscribe(client)
    client.put("/api/notifications/preferences/nuovo_accesso", json={"enabled": False})
    other = TestClient(client.app, base_url=ORIGIN, headers={"Origin": ORIGIN})
    other.post("/api/auth/login", json={"email": user.email, "password": PASSWORD})
    assert other.post("/api/auth/2fa/verify", json={"code": next_code(secret)}).status_code == 204
    assert events.requests == []


def test_paid_proforma_alerts_the_others_not_the_importer(client, db, configured, events):
    importer = login(client, db, "amm@esempio.it")
    importer_browser = subscribe(importer)
    colleague = login(client, db, "admin@esempio.it", Role.ADMIN)
    colleague_browser = subscribe(colleague)
    events.requests.clear()  # the "new login" alerts from the logins above

    center = new_center(importer)
    contract = importer.post(
        "/api/contracts", json=contract_body(center["id"], operator_name="Gelateria Aurora")
    ).json()
    proforma_id = importer.post(f"/api/contracts/{contract['id']}/proforma", json={}).json()[0][
        "id"
    ]
    proforma = db.get(Proforma, proforma_id)
    proforma.status = ProformaStatus.EMESSO
    proforma.issue_date = date(2026, 4, 1)
    proforma.amount_gross = Decimal("1220.00")
    db.commit()

    statement = b"Data;Importo;Descrizione\n02/04/2026;1.220,00;BONIFICO GELATERIA AURORA\n"
    result = importer.post(
        "/api/bank/imports",
        json={"filename": "x.csv", "content_base64": base64.b64encode(statement).decode()},
    ).json()
    assert result["matched"] == 1

    assert len(events.requests) == 1
    message = colleague_browser.read(events.requests[0].content)
    assert message == {
        "title": "Proforma pagato",
        "body": "Gelateria Aurora: 1.220,00 € incassati.",
        "url": "/proforma",
    }
    # Whoever imported does not get an alert about what they just did.
    assert not can_read(importer_browser, events.requests[0].content)


def test_without_keys_alerts_do_no_harm(client, db, events):
    # Notifications not configured: login still works, nothing is sent.
    user, secret = create_user(db, "amm@esempio.it")
    log_in(client, user.email, secret)
    assert events.requests == []
