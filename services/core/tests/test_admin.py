from sqlalchemy import func, select

from app.auth.models import Role, User, UserSession
from tests.helpers import PASSWORD, add_session, create_user, log_in

NEW_USER = {
    "email": "Lucia@Esempio.it",
    "name": "Lucia Bianchi",
    "role": "operatore",
    # Fake test password: gitleaks mistakes it for a real key.
    "temporary_password": "provvisoria-lunga-123",  # gitleaks:allow
}


def admin_client(client, db):
    admin, secret = create_user(db, "admin@esempio.it", Role.ADMIN)
    log_in(client, "admin@esempio.it", secret)
    return admin


def test_only_admins_manage_users(client, db):
    _, secret = create_user(db, "operatore@esempio.it", Role.OPERATORE)
    log_in(client, "operatore@esempio.it", secret)
    assert client.get("/api/users").status_code == 403
    assert client.post("/api/users", json=NEW_USER).status_code == 403
    assert client.get("/api/audit").status_code == 403


def test_no_user_management_without_login(client):
    assert client.get("/api/users").status_code == 401


def test_admin_creates_user_with_temporary_password(client, db):
    admin_client(client, db)
    response = client.post("/api/users", json=NEW_USER)
    assert response.status_code == 201
    created = response.json()
    assert created["email"] == "lucia@esempio.it"
    assert created["role"] == "operatore"
    assert created["must_change_password"] is True
    assert created["totp_enabled"] is False
    # No field in the response holds the password or its hash.
    assert set(created) == {
        "id",
        "email",
        "name",
        "role",
        "must_change_password",
        "totp_enabled",
        "is_active",
    }


def test_email_already_used_is_rejected(client, db):
    admin_client(client, db)
    client.post("/api/users", json=NEW_USER)
    assert client.post("/api/users", json=NEW_USER).status_code == 409


def test_unknown_role_is_rejected(client, db):
    admin_client(client, db)
    assert client.post("/api/users", json={**NEW_USER, "role": "superuser"}).status_code == 422


def test_admin_cannot_remove_their_own_permissions(client, db):
    admin = admin_client(client, db)
    assert client.patch(f"/api/users/{admin.id}", json={"is_active": False}).status_code == 400
    assert client.patch(f"/api/users/{admin.id}", json={"role": "operatore"}).status_code == 400


def test_deactivated_user_is_logged_out_everywhere(client, db):
    admin_client(client, db)
    other, _ = create_user(db, "lucia@esempio.it", Role.OPERATORE)
    other_id = other.id
    add_session(db, other)

    response = client.patch(f"/api/users/{other_id}", json={"is_active": False})
    assert response.status_code == 200
    assert response.json()["is_active"] is False
    sessions = db.scalars(select(UserSession).where(UserSession.user_id == other_id)).all()
    assert sessions == []


def test_reset_2fa_and_password(client, db):
    admin_client(client, db)
    other, _ = create_user(db, "lucia@esempio.it", Role.OPERATORE)

    assert client.post(f"/api/users/{other.id}/reset-2fa").status_code == 204
    reset = client.post(
        f"/api/users/{other.id}/reset-password", json={"temporary_password": "nuova-provvisoria-1"}
    )
    assert reset.status_code == 204

    db.expire_all()
    updated = db.get(User, other.id)
    assert updated.totp_enabled is False
    assert updated.totp_secret_encrypted is None
    assert updated.must_change_password is True


def test_audit_log_visible_to_admin(client, db):
    admin_client(client, db)
    client.post("/api/users", json=NEW_USER)
    entries = client.get("/api/audit").json()
    assert entries[0]["action"] == "user_created"
    assert entries[0]["user_email"] == "admin@esempio.it"
    assert entries[0]["details"]["target"] == "lucia@esempio.it"
    # The temporary password must never end up in the audit log.
    assert NEW_USER["temporary_password"] not in str(entries)
    assert PASSWORD not in str(entries)


def test_delete_a_user_for_good(client, db):
    """A deactivated user too; their audit rows stay."""
    from app.audit import AuditEntry
    from app.bank.models import BankImport

    admin = admin_client(client, db)
    old, _ = create_user(db, "vecchio@esempio.it", Role.OPERATORE)
    old.is_active = False
    add_session(db, old)
    old_entry = AuditEntry(user_id=old.id, action="login_ok", details={"vecchio": True})
    db.add(old_entry)
    db.add(BankImport(filename="estratto.csv", imported_by=old.id))
    db.commit()
    old_entry_id = old_entry.id
    old_id = old.id
    url = f"/api/users/{old_id}"

    # Wrong password: nothing is deleted.
    wrong = client.request("DELETE", url, json={"password": "non-e-questa"})
    assert wrong.status_code == 403
    # Not themselves.
    me = client.request("DELETE", f"/api/users/{admin.id}", json={"password": PASSWORD})
    assert me.status_code == 400

    assert client.request("DELETE", url, json={"password": PASSWORD}).status_code == 204
    db.expire_all()
    assert db.get(User, old_id) is None
    assert db.scalar(select(UserSession).where(UserSession.user_id == old_id)) is None
    # The audit log and the bank statement stay, without the link.
    assert db.get(AuditEntry, old_entry_id).user_id is None
    assert db.scalar(select(BankImport)).imported_by is None
    deleted = db.scalar(select(AuditEntry).where(AuditEntry.action == "user_deleted"))
    assert deleted.details["target"] == "vecchio@esempio.it"
    assert client.request("DELETE", url, json={"password": PASSWORD}).status_code == 404


def test_wiping_the_audit_log_leaves_a_trace(client, db):
    from app.audit import AuditEntry

    admin_client(client, db)
    client.post("/api/users", json=NEW_USER)
    before = db.scalar(select(func.count(AuditEntry.id)))
    assert before >= 2  # login and user created

    wrong = client.post("/api/audit/reset", json={"password": "non-e-questa"})
    assert wrong.status_code == 403
    assert db.scalar(select(func.count(AuditEntry.id))) == before

    response = client.post("/api/audit/reset", json={"password": PASSWORD})
    assert response.json() == {"removed": before}
    entries = client.get("/api/audit").json()
    assert [e["action"] for e in entries] == ["audit_reset"]
    assert entries[0]["user_email"] == "admin@esempio.it"
    assert entries[0]["details"] == {"removed": before}


def test_only_admins_delete_and_wipe(client, db):
    _, secret = create_user(db, "operatore@esempio.it", Role.OPERATORE)
    other, _ = create_user(db, "altro@esempio.it", Role.OPERATORE)
    log_in(client, "operatore@esempio.it", secret)
    body = {"password": PASSWORD}
    assert client.request("DELETE", f"/api/users/{other.id}", json=body).status_code == 403
    assert client.post("/api/audit/reset", json=body).status_code == 403
