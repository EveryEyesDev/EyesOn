"""Outgoing bank movements matched to fixed costs."""

import base64
from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import select

from app.attribution import dashboard
from app.attribution.dashboard import Compare
from app.auth.models import Role
from app.bank.models import BankMovement
from app.costs.models import CostCategory, CostKind, FixedCost, Frequency
from tests.helpers import create_user, log_in

STATEMENT = """Data;Importo;Descrizione
27/11/2026;-2.000,00;BONIFICO STIPENDIO NOVEMBRE
27/11/2026;-3,50;COMMISSIONI BONIFICO
28/11/2026;-2.000,00;BONIFICO STIPENDIO NOVEMBRE BIS
28/11/2026;500,00;BONIFICO IN ENTRATA
"""


@pytest.fixture
def salary(client, db) -> FixedCost:
    _, secret = create_user(db, "amm@esempio.it", Role.AMMINISTRAZIONE)
    log_in(client, "amm@esempio.it", secret)
    cost = FixedCost(
        description="Stipendio",
        category=CostCategory(name="Personale"),
        amount=Decimal("2000"),
        kind=CostKind.RICORRENTE,
        frequency=Frequency.MENSILE,
        start_date=date(2026, 1, 27),
    )
    db.add(cost)
    db.commit()
    raw = base64.b64encode(STATEMENT.encode("cp1252")).decode()
    response = client.post("/api/bank/imports", json={"filename": "n.csv", "content_base64": raw})
    assert response.status_code == 201
    # No automatic matching to costs: it is picked by hand.
    assert response.json()["matched"] == 0
    return cost


def movement(db, text: str) -> BankMovement:
    return db.scalar(select(BankMovement).where(BankMovement.description == text))


def test_salary_pays_the_month_installment(client, db, salary):
    key = f"costo:{salary.id}:2026-11-27"
    items = {i["key"]: i for i in client.get("/api/bank/cost-items?year=2026").json()}
    assert items[key]["left"] == "2000.00"
    assert items[key]["description"] == "Stipendio"

    pay = movement(db, "BONIFICO STIPENDIO NOVEMBRE")
    linked = client.post(f"/api/bank/movements/{pay.id}/link", json={"item": key})
    assert linked.status_code == 200, linked.text
    assert linked.json()["match_label"] == "Costo fisso · Stipendio · rata del 27/11/2026"
    keys = [i["key"] for i in client.get("/api/bank/cost-items?year=2026").json()]
    assert key not in keys

    # The same installment is not paid twice: no duplicates.
    again = movement(db, "BONIFICO STIPENDIO NOVEMBRE BIS")
    refused = client.post(f"/api/bank/movements/{again.id}/link", json={"item": key})
    assert refused.status_code == 409
    # A day on which the cost has no installment.
    wrong = client.post(
        f"/api/bank/movements/{again.id}/link", json={"item": f"costo:{salary.id}:2026-11-20"}
    )
    assert wrong.status_code == 409

    # On unlinking, the recurring cost stays: it was typed by hand.
    assert client.post(f"/api/bank/movements/{pay.id}/unlink").status_code == 200
    assert db.get(FixedCost, salary.id) is not None


def test_bank_fees_become_a_one_off_cost(client, db, salary):
    fee = movement(db, "COMMISSIONI BONIFICO")
    created = client.post(
        f"/api/bank/movements/{fee.id}/occasional-cost",
        json={"description": "Commissioni bonifico", "category_name": " spese  bancarie "},
    )
    assert created.status_code == 200, created.text
    assert created.json()["match_label"] == "Costo occasionale · Commissioni bonifico"
    cost = db.scalar(select(FixedCost).where(FixedCost.from_bank.is_(True)))
    assert (cost.kind, cost.amount, cost.start_date) == (
        CostKind.OCCASIONALE,
        Decimal("3.50"),
        date(2026, 11, 27),
    )
    assert cost.category.name == "spese bancarie"
    # The cost born from the movement is not offered to other movements.
    keys = [i["key"] for i in client.get("/api/bank/cost-items?year=2026").json()]
    assert f"costo:{cost.id}:2026-11-27" not in keys

    # It weighs on the month margin, together with the salary installment.
    data = dashboard.build(db, date(2026, 11, 1), date(2026, 11, 30), Compare.NONE)
    assert data["kpi"]["fixed_cost"] == Decimal("2003.50")
    assert data["kpi"]["margin"] == Decimal("-2003.50")
    [november] = data["months"]
    assert (november["fixed_cost"], november["margin"]) == (Decimal("2003.50"), Decimal("-2003.50"))

    # Already matched: no second cost is created.
    twice = client.post(
        f"/api/bank/movements/{fee.id}/occasional-cost",
        json={"description": "Commissioni", "category_name": "Spese bancarie"},
    )
    assert twice.status_code == 409
    assert db.query(FixedCost).filter_by(from_bank=True).count() == 1

    # On unlinking, the cost born from the movement goes away with it.
    assert client.post(f"/api/bank/movements/{fee.id}/unlink").status_code == 200
    assert db.query(FixedCost).filter_by(from_bank=True).count() == 0


def test_only_outgoing_movements(client, db, salary):
    income = movement(db, "BONIFICO IN ENTRATA")
    refused = client.post(
        f"/api/bank/movements/{income.id}/occasional-cost",
        json={"description": "x", "category_name": "Varie"},
    )
    assert refused.status_code == 409
    missing = client.post(
        f"/api/bank/movements/{movement(db, 'COMMISSIONI BONIFICO').id}/occasional-cost",
        json={"description": "x"},
    )
    assert missing.status_code == 409
