"""Staff reminders and the deadline calendar (ADR-0026)."""

from datetime import date, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.auth.models import Role, User
from app.notifications import service
from app.reminders.models import Reminder
from tests.helpers import ORIGIN, create_user, log_in
from tests.test_contracts import contract_body, new_center


def login(client, db, email, role=Role.AMMINISTRAZIONE) -> TestClient:
    _, secret = create_user(db, email, role)
    other = TestClient(client.app, base_url=ORIGIN, headers={"Origin": ORIGIN})
    log_in(other, email, secret)
    return other


def test_to_dos_tick_and_order(client, db):
    staff = login(client, db, "amm@esempio.it")
    today = date.today()
    later = staff.post(
        "/api/reminders",
        json={"title": "Chiamare il centro", "due_date": str(today + timedelta(days=5))},
    )
    assert later.status_code == 201
    staff.post("/api/reminders", json={"title": "Senza data"})
    urgent = staff.post(
        "/api/reminders",
        json={
            "title": "Rinnovo assicurazione",
            "due_date": str(today),
            "due_time": "09:30",
            "important": True,
        },
    ).json()
    assert urgent["created_by"] == "Mario Rossi" and urgent["can_delete"] is True

    titles = [r["title"] for r in staff.get("/api/reminders").json()]
    # Important first, then by date, undated at the bottom.
    assert titles == ["Rinnovo assicurazione", "Chiamare il centro", "Senza data"]

    done = staff.post(f"/api/reminders/{urgent['id']}/done", json={"done": True}).json()
    assert done["done"] is True and done["done_by"] == "Mario Rossi"
    assert [r["title"] for r in staff.get("/api/reminders", params={"state": "fatti"}).json()] == [
        "Rinnovo assicurazione"
    ]
    undone = staff.post(f"/api/reminders/{urgent['id']}/done", json={"done": False}).json()
    assert undone["done"] is False and undone["done_by"] is None

    # A time without a date makes no sense.
    assert staff.post("/api/reminders", json={"title": "x", "due_time": "10:00"}).status_code == 422
    assert staff.post("/api/reminders", json={"title": ""}).status_code == 422


def test_assigning_and_who_deletes(client, db):
    admin = login(client, db, "admin@esempio.it", Role.ADMIN)
    staff = login(client, db, "amm@esempio.it")
    operator = login(client, db, "op@esempio.it", Role.OPERATORE)
    person = db.scalar(select(User).where(User.email == "op@esempio.it"))

    people = operator.get("/api/reminders/people").json()
    assert {p["id"] for p in people} >= {person.id} and set(people[0]) == {"id", "name"}

    mine = staff.post(
        "/api/reminders", json={"title": "Per l'operatore", "assigned_to_id": person.id}
    ).json()
    assert mine["assigned_to"] == {"id": person.id, "name": "Mario Rossi"}
    assert (
        staff.post("/api/reminders", json={"title": "x", "assigned_to_id": 9999}).status_code == 404
    )

    # The operator role sees the shared list, edits it and ticks it, but cannot
    # delete what someone else wrote.
    assert operator.get("/api/reminders").json()[0]["can_delete"] is False
    changed = operator.put(
        f"/api/reminders/{mine['id']}", json={"title": "Fatto da me", "important": True}
    )
    assert changed.status_code == 200 and changed.json()["assigned_to"] is None
    assert operator.delete(f"/api/reminders/{mine['id']}").status_code == 403
    assert admin.delete(f"/api/reminders/{mine['id']}").status_code == 204
    assert admin.delete(f"/api/reminders/{mine['id']}").status_code == 404


def test_calendar_with_deadlines_per_role(client, db):
    staff = login(client, db, "amm@esempio.it")
    operator = login(client, db, "op@esempio.it", Role.OPERATORE)
    center = new_center(staff)
    start, end = date(2026, 3, 1), date(2026, 3, 31)
    staff.post(
        "/api/contracts",
        json=contract_body(
            center["id"], kind="spot", start_date="2026-02-20", end_date="2026-03-10"
        ),
    )
    staff.post(
        "/api/contracts",
        json=contract_body(
            center["id"], kind="fisso", start_date="2026-03-02", end_date="2027-03-01"
        ),
    )
    staff.post(
        "/api/costs",
        json={
            "description": "Affitto ufficio",
            "category_name": "Ufficio",
            "amount": "900",
            "kind": "ricorrente",
            "frequency": "mensile",
            "start_date": "2026-01-15",
        },
    )
    staff.post(
        "/api/reminders", json={"title": "Riunione", "due_date": "2026-03-10", "important": True}
    )
    staff.post("/api/reminders", json={"title": "Fuori mese", "due_date": "2026-04-10"})

    params = {"start": str(start), "end": str(end)}
    events = staff.get("/api/calendar", params=params).json()
    kinds = [(e["date"], e["kind"], e["title"]) for e in events]
    assert ("2026-03-02", "contratto", "Inizio contratto") in kinds
    assert ("2026-03-15", "costo", "Affitto ufficio") in kinds
    # Same day: the important one first.
    assert kinds.index(("2026-03-10", "promemoria", "Riunione")) < kinds.index(
        ("2026-03-10", "spot", "Fine spot")
    )
    assert all(e["title"] != "Fuori mese" for e in events)

    # The operator role sees reminders and spots, not fixed contracts, costs,
    # proformas.
    seen = {e["kind"] for e in operator.get("/api/calendar", params=params).json()}
    assert seen == {"promemoria", "spot"}

    too_long = {"start": "2026-01-01", "end": "2026-06-30"}
    assert staff.get("/api/calendar", params=too_long).status_code == 400
    backwards = {"start": "2026-03-31", "end": "2026-03-01"}
    assert staff.get("/api/calendar", params=backwards).status_code == 400


def test_morning_notification(client, db):
    login(client, db, "amm@esempio.it")
    operator = db.scalar(select(User).where(User.email == "amm@esempio.it"))
    other, _ = create_user(db, "altro@esempio.it", Role.AMMINISTRAZIONE)
    today = date.today()
    db.add_all(
        [
            Reminder(title="In ritardo", due_date=today - timedelta(days=2)),
            Reminder(title="Oggi importante", due_date=today, important=True),
            Reminder(title="Di un altro", due_date=today, assigned_to_id=other.id),
            Reminder(title="Già fatto", due_date=today, done=True),
            Reminder(title="Domani", due_date=today + timedelta(days=1)),
        ]
    )
    db.commit()
    messages = service._reminders(db, operator, today)
    assert len(messages) == 1
    assert messages[0].body == "Oggi importante e altri 1 (1 in ritardo)."
    assert messages[0].url == "/promemoria"
    assert service._reminders(db, operator, today - timedelta(days=5)) == []
