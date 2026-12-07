"""Push notifications (ADR-0012): subscription, encryption, sending, expired subscriptions."""

import base64
import json
import os
from datetime import date, timedelta

import http_ece
import httpx2
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from sqlalchemy import func, select

from app.auth.models import Role
from app.config import get_settings
from app.notifications import push, service
from app.notifications.models import PushSubscription
from app.notifications.routes import get_push_http
from tests.helpers import create_user, log_in
from tests.test_contracts import contract_body, new_center

ENDPOINT = "https://fcm.googleapis.com/fcm/send/abc123"


def b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


class FakeBrowser:
    """The keys the browser would generate when it subscribes."""

    def __init__(self) -> None:
        self.private_key = ec.generate_private_key(ec.SECP256R1())
        self.auth = os.urandom(16)

    def subscription(self, endpoint: str = ENDPOINT) -> dict:
        public = self.private_key.public_key().public_bytes(
            serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
        )
        return {"endpoint": endpoint, "keys": {"p256dh": b64(public), "auth": b64(self.auth)}}

    def read(self, body: bytes) -> dict:
        plain = http_ece.decrypt(
            body, private_key=self.private_key, auth_secret=self.auth, version="aes128gcm"
        )
        return json.loads(plain)


class FakePushService:
    def __init__(self) -> None:
        self.requests: list[httpx2.Request] = []
        self.status = 201

    def handler(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(request)
        return httpx2.Response(self.status)

    def client(self) -> httpx2.Client:
        return httpx2.Client(transport=httpx2.MockTransport(self.handler))


@pytest.fixture
def configured(monkeypatch):
    monkeypatch.setenv("VAPID_PRIVATE_KEY", push.new_private_key())
    monkeypatch.setenv("VAPID_SUBJECT", "mailto:tests@eyeson.test")
    get_settings.cache_clear()


@pytest.fixture
def push_service(client):
    fake = FakePushService()
    client.app.dependency_overrides[get_push_http] = lambda: fake.client
    return fake


@pytest.fixture
def staff(client, db):
    _, secret = create_user(db, "amm@esempio.it", Role.AMMINISTRAZIONE)
    log_in(client, "amm@esempio.it", secret)


def test_without_keys_notifications_are_off(client, staff):
    assert client.get("/api/notifications/config").json() == {
        "configured": False,
        "public_key": None,
    }
    body = FakeBrowser().subscription()
    assert client.post("/api/notifications/subscriptions", json=body).status_code == 400


def test_public_key_for_the_browser(client, staff, configured):
    config = client.get("/api/notifications/config").json()
    assert config["configured"]
    # Uncompressed P-256 public key: 65 bytes, the first is 4.
    raw = push.b64url_decode(config["public_key"])
    assert len(raw) == 65 and raw[0] == 4


@pytest.mark.parametrize(
    "endpoint",
    [
        "http://fcm.googleapis.com/fcm/send/abc",  # not https
        "https://169.254.169.254/latest/meta-data/",  # internal AWS address
        "https://fcm.googleapis.com.sito-cattivo.example/x",  # fake suffix
        "https://user@fcm.googleapis.com/x",  # credentials in the address
        "https://fcm.googleapis.com:8443/x",  # different port
        "https://localhost/x",
    ],
)
def test_subscription_only_to_known_push_services(client, staff, configured, endpoint):
    body = FakeBrowser().subscription(endpoint)
    assert client.post("/api/notifications/subscriptions", json=body).status_code == 422


def test_allowed_browser_push_services():
    for endpoint in (
        ENDPOINT,
        "https://updates.push.services.mozilla.com/wpush/v2/x",
        "https://web.push.apple.com/QGx",
        "https://wns2-db5p.notify.windows.com/w/?token=x",
    ):
        assert push.is_allowed_endpoint(endpoint)


def test_subscription_and_encrypted_test_notification(client, db, staff, configured, push_service):
    browser = FakeBrowser()
    assert (
        client.post("/api/notifications/subscriptions", json=browser.subscription()).status_code
        == 204
    )
    assert client.post("/api/notifications/test").json() == {"sent": 1, "failed": 0}

    request = push_service.requests[0]
    assert str(request.url) == ENDPOINT
    assert request.headers["authorization"].startswith("vapid t=")
    assert request.headers["content-encoding"] == "aes128gcm"
    assert int(request.headers["ttl"]) > 0
    # Only the browser, with its private key, can read the message.
    assert browser.read(request.content)["title"] == "Notifiche attive"


def test_same_subscription_twice_does_not_duplicate(client, db, staff, configured):
    body = FakeBrowser().subscription()
    client.post("/api/notifications/subscriptions", json=body)
    client.post("/api/notifications/subscriptions", json=body)
    assert db.scalar(select(func.count(PushSubscription.id))) == 1


def test_unsubscribe_only_your_own(client, db, staff, configured):
    body = FakeBrowser().subscription()
    client.post("/api/notifications/subscriptions", json=body)
    _, secret = create_user(db, "altro@esempio.it", Role.OPERATORE)
    log_in(client, "altro@esempio.it", secret)
    client.request("DELETE", "/api/notifications/subscriptions", json={"endpoint": ENDPOINT})
    assert db.scalar(select(func.count(PushSubscription.id))) == 1


def test_expired_subscription_is_deleted(client, db, staff, configured, push_service):
    client.post("/api/notifications/subscriptions", json=FakeBrowser().subscription())
    push_service.status = 410
    assert client.post("/api/notifications/test").json() == {"sent": 0, "failed": 0}
    assert db.scalar(select(func.count(PushSubscription.id))) == 0


def test_daily_alerts(client, db, staff, configured, push_service):
    browser = FakeBrowser()
    client.post("/api/notifications/subscriptions", json=browser.subscription())
    center = new_center(client)
    today = date.today()
    client.post(
        "/api/contracts",
        json=contract_body(
            center["id"],
            kind="spot",
            start_date=str(today - timedelta(days=20)),
            end_date=str(today + timedelta(days=3)),
        ),
    )
    report = service.send_daily(db, push_service.client(), today)
    assert report.sent == 1
    message = browser.read(push_service.requests[0].content)
    assert message["title"] == "Spot in scadenza"
    assert "tra 3 giorni" in message["body"]
    assert message["url"] == "/spot"


def test_no_news_no_notifications(client, db, staff, configured, push_service):
    client.post("/api/notifications/subscriptions", json=FakeBrowser().subscription())
    assert service.send_daily(db, push_service.client(), date.today()).sent == 0
    assert push_service.requests == []


def test_sending_refuses_disallowed_addresses():
    with pytest.raises(ValueError):
        push.send(
            httpx2.Client(),
            "https://169.254.169.254/x",
            "a",
            "b",
            b"{}",
            push.new_private_key(),
            "mailto:x@y.z",
        )
