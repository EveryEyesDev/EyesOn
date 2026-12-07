"""Fixed costs: categories, recurring and one-off, yearly totals (ADR-0022)."""

from datetime import date
from decimal import Decimal

from sqlalchemy import select

from app.audit import AuditEntry
from app.auth.models import Role
from app.costs import service
from app.costs.models import CostCategory, CostKind, FixedCost, Frequency
from tests.helpers import create_user, log_in

RENT = {
    "description": "Affitto ufficio",
    "category_name": "Ufficio",
    "amount": "1200",
    "kind": "ricorrente",
    "frequency": "mensile",
    "start_date": "2026-03-31",
    "end_date": "2026-08-31",
}


def _staff(client, db, role=Role.AMMINISTRAZIONE):
    _, secret = create_user(db, "amm@esempio.it", role)
    log_in(client, "amm@esempio.it", secret)


def test_recurring_cost_falls_every_month_even_at_month_end():
    cost = FixedCost(
        amount=Decimal("100"),
        kind=CostKind.RICORRENTE,
        frequency=Frequency.MENSILE,
        start_date=date(2026, 1, 31),
        end_date=None,
    )
    dates = list(service.occurrences(cost, date(2026, 1, 1), date(2026, 4, 30)))
    # February has no 31st: it falls on the last day of the month.
    assert dates == [date(2026, 1, 31), date(2026, 2, 28), date(2026, 3, 31), date(2026, 4, 30)]


def test_quarterly_with_end_date_and_one_off():
    quarterly = FixedCost(
        amount=Decimal("300"),
        kind=CostKind.RICORRENTE,
        frequency=Frequency.TRIMESTRALE,
        start_date=date(2025, 11, 10),
        end_date=date(2026, 8, 10),
    )
    assert list(service.occurrences(quarterly, date(2026, 1, 1), date(2026, 12, 31))) == [
        date(2026, 2, 10),
        date(2026, 5, 10),
        date(2026, 8, 10),
    ]
    assert service.cost_in_year(quarterly, 2026) == Decimal("900")
    once = FixedCost(amount=Decimal("50"), kind=CostKind.OCCASIONALE, start_date=date(2026, 7, 1))
    assert service.monthly([quarterly, once], 2026)[6] == Decimal("50")
    assert service.next_date(quarterly, date(2026, 3, 1)) == date(2026, 5, 10)
    assert service.next_date(quarterly, date(2026, 9, 1)) is None


def test_create_cost_with_new_category_and_totals(client, db):
    _staff(client, db)
    response = client.post("/api/costs", json=RENT)
    assert response.status_code == 201
    body = response.json()
    assert body["category"] == "Ufficio"
    # March to August: 6 months.
    assert Decimal(body["year_total"]) == Decimal("7200")

    # The same category written another way: reused, not duplicated.
    other = {
        "description": "Pulizie",
        "category_name": "  ufficio ",
        "amount": "80.50",
        "kind": "occasionale",
        "start_date": "2026-05-02",
        # Ignored for a one-off cost.
        "frequency": "mensile",
        "end_date": "2026-12-31",
    }
    response = client.post("/api/costs", json=other)
    assert response.status_code == 201
    assert response.json()["frequency"] is None and response.json()["end_date"] is None
    assert db.scalar(select(CostCategory).where(CostCategory.name == "Ufficio")) is not None
    assert len(db.scalars(select(CostCategory)).all()) == 1

    data = client.get("/api/costs", params={"year": 2026}).json()
    assert Decimal(data["total"]) == Decimal("7280.50")
    assert Decimal(data["months"][4]) == Decimal("1280.50")
    assert Decimal(data["months"][0]) == Decimal("0")
    assert data["categories"] == [
        {"id": data["categories"][0]["id"], "name": "Ufficio", "total": "7280.50"}
    ]
    assert [c["description"] for c in data["costs"]] == ["Affitto ufficio", "Pulizie"]
    # Nothing in 2025.
    assert client.get("/api/costs", params={"year": 2025}).json()["costs"] == []
    assert db.scalar(select(AuditEntry).where(AuditEntry.action == "fixed_cost_created"))


def test_field_rules(client, db):
    _staff(client, db)
    no_frequency = {**RENT, "frequency": None}
    assert client.post("/api/costs", json=no_frequency).status_code == 422
    backwards = {**RENT, "end_date": "2026-01-01"}
    assert client.post("/api/costs", json=backwards).status_code == 422
    no_category = {**RENT, "category_name": " "}
    assert client.post("/api/costs", json=no_category).status_code == 422
    both = {**RENT, "category_id": 1}
    assert client.post("/api/costs", json=both).status_code == 422
    assert client.post("/api/costs", json={**RENT, "amount": "0"}).status_code == 422
    missing = {**RENT, "category_name": None, "category_id": 999}
    assert client.post("/api/costs", json=missing).status_code == 404


def test_update_delete_and_categories(client, db):
    _staff(client, db)
    created = client.post("/api/costs", json=RENT).json()
    category = created["category_id"]
    changed = {**RENT, "category_name": None, "category_id": category, "amount": "1500"}
    response = client.put(f"/api/costs/{created['id']}", json=changed)
    assert response.status_code == 200
    assert Decimal(response.json()["amount"]) == Decimal("1500")

    # A category in use cannot be deleted; it can be renamed.
    assert client.delete(f"/api/costs/categories/{category}").status_code == 409
    renamed = client.patch(f"/api/costs/categories/{category}", json={"name": "Sede"})
    assert renamed.json() == {"id": category, "name": "Sede", "costs": 1}
    client.post("/api/costs", json={**RENT, "category_name": "Altro"})
    other = db.scalar(select(CostCategory).where(CostCategory.name == "Altro"))
    clash = client.patch(f"/api/costs/categories/{other.id}", json={"name": "sede"})
    assert clash.status_code == 409

    assert client.delete(f"/api/costs/{created['id']}").status_code == 204
    assert client.delete(f"/api/costs/{created['id']}").status_code == 404
    assert client.delete(f"/api/costs/categories/{category}").status_code == 204
    names = [c["name"] for c in client.get("/api/costs/categories").json()]
    assert names == ["Altro"]


def test_admin_and_accounting_only(client, db):
    _staff(client, db, Role.OPERATORE)
    assert client.get("/api/costs", params={"year": 2026}).status_code == 403
    assert client.post("/api/costs", json=RENT).status_code == 403
