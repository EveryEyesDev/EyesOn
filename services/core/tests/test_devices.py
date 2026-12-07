"""QR login from the phone and linked devices (ADR-0003)."""

from datetime import timedelta

import pyotp
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.auth import devices, security
from app.auth.models import DeviceLink, UserSession
from tests.helpers import ORIGIN, PASSWORD, create_user, log_in

DESKTOP_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)

PHONE_UA = (
    "Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Mobile Safari/537.36"
)


@pytest.fixture
def codes(monkeypatch) -> list[str]:
    """The codes of the generated QRs: the test has no camera, so it reads them here."""
    made: list[str] = []
    real = security.new_session_token

    def remember() -> tuple[str, str]:
        code, code_hash = real()
        made.append(code)
        return code, code_hash

    monkeypatch.setattr(devices.security, "new_session_token", remember)
    return made


@pytest.fixture
def phone_and_desktop(client, db):
    """The phone logged in with the code, the computer with the password alone."""
    user, secret = create_user(db)
    client.headers["User-Agent"] = PHONE_UA
    log_in(client, user.email, secret)
    desktop = TestClient(
        client.app, base_url=ORIGIN, headers={"Origin": ORIGIN, "User-Agent": DESKTOP_UA}
    )
    response = desktop.post("/api/auth/login", json={"email": user.email, "password": PASSWORD})
    assert response.json() == {"next_step": "verify_2fa"}
    return client, desktop, user


def test_qr_login(phone_and_desktop, codes, db):
    phone, desktop, _ = phone_and_desktop
    started = desktop.post("/api/auth/qr/start")
    assert started.status_code == 200
    assert started.json()["qr_code"].startswith("data:image/svg+xml")
    assert desktop.get("/api/auth/qr/status").json() == {"status": "pending"}
    assert desktop.get("/api/auth/me").status_code == 401

    # The phone sees who is asking to log in, then approves.
    info = phone.post("/api/auth/qr/inspect", json={"code": codes[0]}).json()
    assert info["device"] == "Chrome su Windows"
    approve = phone.post("/api/auth/qr/approve", json={"code": codes[0], "remember": True})
    assert approve.status_code == 204

    assert desktop.get("/api/auth/qr/status").json() == {"status": "approved"}
    assert desktop.get("/api/auth/me").status_code == 200
    linked = db.scalar(select(UserSession).where(UserSession.user_agent == DESKTOP_UA))
    assert linked.long_lived and not linked.pending_2fa
    # The QR works only once.
    again = phone.post("/api/auth/qr/approve", json={"code": codes[0]})
    assert again.status_code == 404
    assert db.scalar(select(DeviceLink)) is None


def test_another_users_qr_cannot_be_approved(phone_and_desktop, codes, client, db):
    _, desktop, _ = phone_and_desktop
    desktop.post("/api/auth/qr/start")
    other, other_secret = create_user(db, "altro@esempio.it")
    stranger = TestClient(
        client.app, base_url=ORIGIN, headers={"Origin": ORIGIN, "User-Agent": PHONE_UA}
    )
    log_in(stranger, other.email, other_secret)

    # Same answer as a code that does not exist: nothing is revealed.
    assert stranger.post("/api/auth/qr/inspect", json={"code": codes[0]}).status_code == 404
    assert stranger.post("/api/auth/qr/approve", json={"code": codes[0]}).status_code == 404
    assert desktop.get("/api/auth/qr/status").json() == {"status": "pending"}


def test_expired_qr(phone_and_desktop, codes, db):
    phone, desktop, _ = phone_and_desktop
    desktop.post("/api/auth/qr/start")
    link = db.scalar(select(DeviceLink))
    link.expires_at = security.utc_now() - timedelta(seconds=1)
    db.commit()

    assert phone.post("/api/auth/qr/approve", json={"code": codes[0]}).status_code == 404
    assert desktop.get("/api/auth/qr/status").json() == {"status": "expired"}


def test_a_new_qr_cancels_the_previous_one(phone_and_desktop, codes):
    phone, desktop, _ = phone_and_desktop
    desktop.post("/api/auth/qr/start")
    desktop.post("/api/auth/qr/start")
    assert phone.post("/api/auth/qr/inspect", json={"code": codes[0]}).status_code == 404
    assert phone.post("/api/auth/qr/inspect", json={"code": codes[1]}).status_code == 200


def test_without_a_full_login_nothing_is_approved(phone_and_desktop, codes, client, db):
    _, desktop, user = phone_and_desktop
    desktop.post("/api/auth/qr/start")
    # A second browser with the password alone (pending session).
    half = TestClient(client.app, base_url=ORIGIN, headers={"Origin": ORIGIN})
    half.post("/api/auth/login", json={"email": user.email, "password": PASSWORD})
    assert half.post("/api/auth/qr/approve", json={"code": codes[0]}).status_code == 401
    # And without the password the QR cannot even be requested.
    nobody = TestClient(client.app, base_url=ORIGIN, headers={"Origin": ORIGIN})
    assert nobody.post("/api/auth/qr/start").status_code == 401


def test_devices_list_and_unlink(phone_and_desktop, codes, db):
    phone, desktop, _ = phone_and_desktop
    desktop.post("/api/auth/qr/start")
    phone.post("/api/auth/qr/approve", json={"code": codes[0]})
    desktop.get("/api/auth/qr/status")

    listed = phone.get("/api/auth/devices").json()
    assert len(listed) == 2
    assert [d["current"] for d in listed].count(True) == 1
    computer = next(d for d in listed if d["device"] == "Chrome su Windows")
    assert computer["long_lived"] is True
    # No cookie data in the list.
    assert all(len(d["id"]) < 40 for d in listed)

    assert phone.delete(f"/api/auth/devices/{computer['id']}").status_code == 204
    assert desktop.get("/api/auth/me").status_code == 401
    assert phone.delete("/api/auth/devices/inesistente").status_code == 404


def test_other_users_devices_cannot_be_unlinked(phone_and_desktop, client, db):
    phone, _, _ = phone_and_desktop
    other, other_secret = create_user(db, "altro@esempio.it")
    stranger = TestClient(client.app, base_url=ORIGIN, headers={"Origin": ORIGIN})
    log_in(stranger, other.email, other_secret)
    theirs = stranger.get("/api/auth/devices").json()[0]["id"]
    assert phone.delete(f"/api/auth/devices/{theirs}").status_code == 404
    assert stranger.get("/api/auth/me").status_code == 200


def test_remember_the_device(client, db):
    user, secret = create_user(db)
    client.post("/api/auth/login", json={"email": user.email, "password": PASSWORD})
    code = pyotp.TOTP(secret).now()
    response = client.post("/api/auth/2fa/verify", json={"code": code, "remember": True})
    assert response.status_code == 204
    assert "Max-Age=2592000" in response.headers["set-cookie"]

    # Three hours unused: a normal session would have expired, this one has
    # not.
    session = db.scalar(select(UserSession).where(UserSession.pending_2fa.is_(False)))
    assert session.long_lived
    session.last_seen_at = security.utc_now() - timedelta(hours=3)
    db.commit()
    assert client.get("/api/auth/me").status_code == 200


@pytest.mark.parametrize(
    ("agent", "label"),
    [
        (DESKTOP_UA, "Chrome su Windows"),
        (
            "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 "
            "(KHTML, like Gecko) Version/18.0 Mobile/15E148 Safari/604.1",
            "Safari su iPhone",
        ),
        (
            "Mozilla/5.0 (X11; Linux x86_64; rv:132.0) Gecko/20100101 Firefox/132.0",
            "Firefox su Linux",
        ),
        (None, "Browser sconosciuto"),
    ],
)
def test_device_name(agent, label):
    assert devices.device_label(agent) == label


def test_the_computer_asks_for_the_qr_and_the_phone_approves_it(
    phone_and_desktop, codes, client, db
):
    # The main device is always the phone.
    phone, desktop, user = phone_and_desktop
    desktop.post("/api/auth/qr/start")
    # A computer already logged in does not approve another computer's QR.
    other_pc = TestClient(
        client.app, base_url=ORIGIN, headers={"Origin": ORIGIN, "User-Agent": DESKTOP_UA}
    )
    _, secret = create_user(db, "pc@esempio.it")
    log_in(other_pc, "pc@esempio.it", secret)
    assert other_pc.post("/api/auth/qr/inspect", json={"code": codes[0]}).status_code == 403
    assert other_pc.post("/api/auth/qr/approve", json={"code": codes[0]}).status_code == 403
    # A phone halfway through login does not ask for the QR: it logs in with
    # the code.
    half_phone = TestClient(
        client.app, base_url=ORIGIN, headers={"Origin": ORIGIN, "User-Agent": PHONE_UA}
    )
    half_phone.post("/api/auth/login", json={"email": user.email, "password": PASSWORD})
    assert half_phone.post("/api/auth/qr/start").status_code == 409
    # The real phone approves.
    assert phone.post("/api/auth/qr/approve", json={"code": codes[0]}).status_code == 204


def test_recognising_a_phone():
    assert devices.is_phone(PHONE_UA)
    assert devices.is_phone("Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) Safari/604.1")
    assert not devices.is_phone(DESKTOP_UA)
    tablet = "Mozilla/5.0 (Linux; Android 14; SM-X710) Chrome/131.0 Safari/537.36"
    assert not devices.is_phone(tablet)
    assert not devices.is_phone(None)
