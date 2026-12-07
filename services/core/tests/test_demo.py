"""Demo data for presentations: it loads, the demo bank statement puts the
reconciliation to the test, and it goes away without touching the rest
(ADR-0013).
"""

import base64
from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import func, select

from app import demo, demo_world
from app.attribution import engine
from app.attribution.models import LineAllocation, Sector
from app.auth.models import Role
from app.bank.models import BankImport, BankMovement
from app.contracts.models import Contract, ContractTemplate, ShoppingCenter
from app.costs.models import FixedCost
from app.fic.models import Counterparty, Direction, Document, DocumentLine, SyncRun
from app.fic.sync import missing_years
from app.proforma.models import Proforma, ProformaStatus
from tests.helpers import create_user, log_in
from tests.test_contracts import contract_body, new_center


@pytest.fixture
def staff(client, db):
    _, secret = create_user(db, "amm@esempio.it", Role.AMMINISTRAZIONE)
    log_in(client, "amm@esempio.it", secret)


def upload(client, raw: bytes, name="estratto-demo.csv") -> dict:
    response = client.post(
        "/api/bank/imports",
        json={"filename": name, "content_base64": base64.b64encode(raw).decode()},
    )
    assert response.status_code == 201, response.text
    return response.json()


def by_operator(db) -> dict[str, Proforma]:
    return {p.contract.operator_name: p for p in db.scalars(select(Proforma)).all()}


def movement(db, text: str) -> BankMovement:
    return db.scalar(select(BankMovement).where(BankMovement.description.contains(text)))


def test_demo_and_reconciliation(client, db, staff):
    new_center(client)
    proformas = demo.load(db)
    db.commit()
    assert len(proformas) == 8
    # Nothing goes to Fatture in Cloud: only DEMO numbers, no FIC id.
    assert all(p.fic_id is None for p in proformas)
    assert {p.fic_number for p in proformas if p.fic_number} == {f"DEMO-{n}" for n in range(1, 8)}

    result = upload(client, demo.statement_csv())
    assert result == {"new_rows": 11, "duplicate_rows": 0, "matched": 4}
    p = by_operator(db)
    for proforma in p.values():
        db.refresh(proforma)

    # Paid in full by someone else: the only proforma with that amount.
    assert movement(db, "ROSSI MARIO").proforma_id == p["Gelateria Aurora"].id
    assert p["Gelateria Aurora"].status == ProformaStatus.PAGATO
    # Same amount on two proformas: without a name it stays unmatched, with the
    # name it goes to its own.
    assert movement(db, "RIF 448812").proforma_id is None
    assert movement(db, "PROFUMI BOREALE").proforma_id == p["Profumi Boreale"].id
    assert p["Cover Cometa"].status == ProformaStatus.EMESSO
    # Deposit and balance with the name: paid on the balance date.
    assert p["Occhiali Delta"].status == ProformaStatus.PAGATO
    assert p["Occhiali Delta"].paid_on == date(2026, 11, 12)
    # Deposit without a name, payment before the proforma, cumulative, draft.
    assert movement(db, "ACCONTO SPAZIO").proforma_id is None
    assert movement(db, "FENICE").proforma_id is None
    assert movement(db, "CUMULATIVO").proforma_id is None
    assert movement(db, "CANDELE LUNA").proforma_id is None
    assert p["Candele Luna"].status == ProformaStatus.BOZZA
    # Overdue and unpaid.
    assert p["Gioielli Iris"].status == ProformaStatus.EMESSO

    # The same file twice: all duplicates.
    assert upload(client, demo.statement_csv())["new_rows"] == 0


def test_demo_is_removed_without_touching_the_rest(client, db, staff):
    center = new_center(client)
    real = client.post("/api/contracts", json=contract_body(center["id"])).json()
    client.post(f"/api/contracts/{real['id']}/proforma", json={})
    real_movement = b"Data;Importo;Descrizione\n01/11/2026;100,00;BONIFICO VERO\n"
    upload(client, real_movement, "vero.csv")

    demo.load(db)
    db.commit()
    upload(client, demo.statement_csv())
    # A real movement matched by hand to a demo proforma.
    eclisse = by_operator(db)["Borse Eclisse"]
    true_one = movement(db, "BONIFICO VERO")
    assert (
        client.post(
            f"/api/bank/movements/{true_one.id}/link", json={"proforma_id": eclisse.id}
        ).status_code
        == 200
    )

    removed = demo.remove(db)
    db.commit()
    assert (removed.contracts, removed.proformas, removed.movements, removed.templates) == (
        8,
        8,
        11,
        2,
    )
    assert removed.unlinked == 1

    # Only the real data is left, the real movement unmatched again.
    assert db.scalar(select(func.count(Contract.id))) == 1
    assert db.scalar(select(func.count(Proforma.id))) == 1
    assert db.scalars(select(BankMovement.description)).all() == ["BONIFICO VERO"]
    assert movement(db, "BONIFICO VERO").proforma_id is None
    assert db.scalars(select(BankImport.filename)).all() == ["vero.csv"]
    names = db.scalars(select(ContractTemplate.name)).all()
    assert not any(name.endswith(demo.TEMPLATE_SUFFIX) for name in names)


def test_demo_loads_once_and_can_be_reloaded(client, db, staff):
    new_center(client)
    demo.load(db)
    db.commit()
    with pytest.raises(demo.DemoError):
        demo.load(db)
    demo.remove(db)
    db.commit()
    assert len(demo.load(db)) == 8


def test_on_an_empty_database_the_demo_brings_its_own_business(db):
    demo.load(db)
    db.commit()
    assert db.scalar(select(func.count(ShoppingCenter.id))) == len(demo_world.CENTERS)
    documents = db.scalars(select(Document)).all()
    assert documents and all(d.fic_id < 0 for d in documents)
    # Every demo invoice names its center, so the attribution leaves nothing
    # behind.
    assert engine.recompute(db, 2025) == 0
    revenue = db.scalar(
        select(func.sum(LineAllocation.amount))
        .join(DocumentLine)
        .join(Document)
        .where(Document.direction == Direction.ISSUED)
    )
    assert revenue > 0
    # The demo years count as imported: no "never imported" warning.
    assert missing_years(db, {2024, 2025, 2026}, date(2026, 12, 1)) == []

    removed = demo.remove(db)
    db.commit()
    assert removed.centers == len(demo_world.CENTERS)
    for model in (ShoppingCenter, Document, Counterparty, Sector, FixedCost, SyncRun):
        assert db.scalar(select(func.count()).select_from(model)) == 0


def test_demo_and_real_data_do_not_mix(client, db, staff):
    # A real 1,220 euro proforma like Aurora's demo one. The two used to
    # compete for the same payment; now the demo movement goes to the demo
    # proforma and the real one to the real proforma.
    center = new_center(client)
    real = client.post("/api/contracts", json=contract_body(center["id"])).json()
    client.post(f"/api/contracts/{real['id']}/proforma", json={})
    vero = db.scalar(select(Proforma))
    vero.status = ProformaStatus.EMESSO
    vero.fic_number = "123"
    vero.issue_date = date(2026, 11, 1)
    vero.amount_gross = Decimal("1220.00")
    db.commit()

    demo.load(db)
    db.commit()
    upload(client, demo.statement_csv())
    db.expire_all()
    assert by_operator(db)["Gelateria Aurora"].status == ProformaStatus.PAGATO
    assert db.get(Proforma, vero.id).status == ProformaStatus.EMESSO

    upload(client, b"Data;Importo;Descrizione\n15/11/2026;1.220,00;BONIFICO VERO\n", "vero.csv")
    db.expire_all()
    assert movement(db, "BONIFICO VERO").proforma_id == vero.id
    assert db.get(Proforma, vero.id).status == ProformaStatus.PAGATO

    # A demo movement matched by hand to the real proforma, which shows as
    # paid: removing the demo sets the real proforma back to "emesso".
    client.post(f"/api/bank/movements/{movement(db, 'BONIFICO VERO').id}/unlink")
    rossi = movement(db, "ROSSI MARIO")  # 1,220, matched to Aurora
    client.post(f"/api/bank/movements/{rossi.id}/unlink")
    linked = client.post(f"/api/bank/movements/{rossi.id}/link", json={"proforma_id": vero.id})
    assert linked.status_code == 200
    db.expire_all()
    assert db.get(Proforma, vero.id).status == ProformaStatus.PAGATO

    removed = demo.remove(db)
    db.commit()
    assert removed.unlinked == 1
    db.expire_all()
    assert db.get(Proforma, vero.id).status == ProformaStatus.EMESSO
    assert db.scalars(select(BankMovement.description)).all() == ["BONIFICO VERO"]
