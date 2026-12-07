"""Reconciling the bank statement with the proformas: every case in a single
file, the way the bank would export it (ADR-0009).

The open proformas (issued on FIC, not paid):
- Gelateria Aurora: 1,220.00 from 01/04
- Profumi Boreale: 2,440.00 from 01/04
- Cover Cometa: 2,440.00 from 01/04 (same amount as Boreale)
- Occhiali Delta: 3,000.00 from 01/04
- Borse Eclisse: 1,500.00 from 01/04
- Tè Fenice: 900.00 from 20/04
"""

import base64
from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import select

from app.auth.models import Role
from app.bank.models import BankMovement
from app.proforma.models import Proforma, ProformaStatus
from tests.helpers import create_user, log_in
from tests.test_contracts import contract_body, new_center

STATEMENT = """Intestatario;EYESON SRL
Data contabile;Data valuta;Importo;Descrizione operazione
02/04/2026;02/04/2026;1.220,00;BONIFICO SEPA DA ROSSI MARIO CAUSALE SALDO APRILE
03/04/2026;03/04/2026;2.440,00;BONIFICO DA PROFUMI BOREALE SRL PROFORMA APRILE
04/04/2026;04/04/2026;2.440,00;BONIFICO ISTANTANEO RIF 99812 APRILE
05/04/2026;05/04/2026;1.000,00;BONIFICO OCCHIALI DELTA ACCONTO
06/04/2026;06/04/2026;2.000,00;BONIFICO OCCHIALI DELTA SALDO
07/04/2026;07/04/2026;500,00;BONIFICO ACCONTO SPAZIO APRILE
08/04/2026;08/04/2026;3.400,00;BONIFICO CUMULATIVO DUE PROFORMA
10/04/2026;10/04/2026;900,00;BONIFICO FENICE ANTICIPO
11/04/2026;11/04/2026;-1.200,00;PAGAMENTO CANONE CENTRO
""".encode("cp1252")


def make_proforma(client, db, center_id, operator: str, gross: str, issued: date) -> Proforma:
    contract = client.post(
        "/api/contracts", json=contract_body(center_id, operator_name=operator)
    ).json()
    proforma_id = client.post(f"/api/contracts/{contract['id']}/proforma", json={}).json()[0]["id"]
    proforma = db.get(Proforma, proforma_id)
    proforma.status = ProformaStatus.EMESSO
    proforma.amount_gross = Decimal(gross)
    proforma.issue_date = issued
    db.commit()
    return proforma


@pytest.fixture
def proformas(client, db) -> dict[str, Proforma]:
    _, secret = create_user(db, "amm@esempio.it", Role.AMMINISTRAZIONE)
    log_in(client, "amm@esempio.it", secret)
    center = new_center(client)["id"]
    april = date(2026, 4, 1)
    return {
        "aurora": make_proforma(client, db, center, "Gelateria Aurora", "1220.00", april),
        "boreale": make_proforma(client, db, center, "Profumi Boreale", "2440.00", april),
        "cometa": make_proforma(client, db, center, "Cover Cometa", "2440.00", april),
        "delta": make_proforma(client, db, center, "Occhiali Delta", "3000.00", april),
        "eclisse": make_proforma(client, db, center, "Borse Eclisse", "1500.00", april),
        "fenice": make_proforma(client, db, center, "Tè Fenice", "900.00", date(2026, 4, 20)),
    }


def movement(db, description: str) -> BankMovement:
    return db.scalar(select(BankMovement).where(BankMovement.description.contains(description)))


def test_every_reconciliation_case(client, db, proformas):
    response = client.post(
        "/api/bank/imports",
        json={"filename": "aprile.csv", "content_base64": base64.b64encode(STATEMENT).decode()},
    )
    assert response.status_code == 201, response.text
    # Matched on their own: Aurora, Boreale, Cometa and Delta's two payments.
    assert response.json() == {"new_rows": 9, "duplicate_rows": 0, "matched": 5}
    for p in proformas.values():
        db.refresh(p)

    # 1. Full payment, a single proforma with that amount: matched even if
    #    someone else pays (ROSSI MARIO), and the proforma is paid.
    assert movement(db, "ROSSI MARIO").proforma_id == proformas["aurora"].id
    assert proformas["aurora"].status == ProformaStatus.PAGATO
    assert proformas["aurora"].paid_on == date(2026, 4, 2)

    # 2. Same amount on two proformas: the one named in the reference wins.
    assert movement(db, "PROFUMI BOREALE").proforma_id == proformas["boreale"].id
    assert proformas["boreale"].status == ProformaStatus.PAGATO

    # 3. Same amount and no name: movements are matched in file order and
    #    Boreale is already paid by case 2, so only one 2,440 proforma is left
    #    (Cometa). The real doubt is in the last test.
    assert movement(db, "RIF 99812").proforma_id == proformas["cometa"].id
    assert proformas["cometa"].status == ProformaStatus.PAGATO

    # 4. Deposit with the operator's name: matched, the proforma stays issued.
    # 5. Balance with the name: equal to what is left, the proforma becomes
    #    paid on the balance date.
    assert movement(db, "DELTA ACCONTO").proforma_id == proformas["delta"].id
    assert movement(db, "DELTA SALDO").proforma_id == proformas["delta"].id
    assert proformas["delta"].status == ProformaStatus.PAGATO
    assert proformas["delta"].paid_on == date(2026, 4, 6)

    # 6. Deposit without a name: nobody knows whose it is, it stays unmatched.
    assert movement(db, "ACCONTO SPAZIO").proforma_id is None
    assert proformas["eclisse"].status == ProformaStatus.EMESSO

    # 7. Bigger than any open proforma: never on its own.
    assert movement(db, "CUMULATIVO").proforma_id is None

    # 8. Paid before the proforma existed (20/04): it is not its payment.
    assert movement(db, "FENICE ANTICIPO").proforma_id is None
    assert proformas["fenice"].status == ProformaStatus.EMESSO

    # 9. Outgoing movements are never matched.
    assert movement(db, "CANONE CENTRO").proforma_id is None


def test_manual_cases_after_the_import(client, db, proformas):
    client.post(
        "/api/bank/imports",
        json={"filename": "aprile.csv", "content_base64": base64.b64encode(STATEMENT).decode()},
    )
    eclisse = proformas["eclisse"]

    # The deposit without a name is matched by whoever knows whose it is: 1,000
    # still to pay.
    deposit = movement(db, "ACCONTO SPAZIO")
    linked = client.post(f"/api/bank/movements/{deposit.id}/link", json={"proforma_id": eclisse.id})
    assert linked.status_code == 200
    db.refresh(eclisse)
    assert eclisse.status == ProformaStatus.EMESSO
    listed = client.get("/api/proforma", params={"year": date.today().year}).json()
    assert Decimal(next(p for p in listed if p["id"] == eclisse.id)["paid_amount"]) == 500

    # The cumulative payment exceeds what is left: rejected, with the reason.
    lump = movement(db, "CUMULATIVO")
    refused = client.post(f"/api/bank/movements/{lump.id}/link", json={"proforma_id": eclisse.id})
    assert refused.status_code == 409
    assert "supera" in refused.json()["detail"]

    # A proforma already paid takes no more payments.
    paid = client.post(
        f"/api/bank/movements/{lump.id}/link", json={"proforma_id": proformas["aurora"].id}
    )
    assert paid.status_code == 409

    # Unlinking Delta's balance sets the proforma back to issued, with the
    # deposit.
    balance = movement(db, "DELTA SALDO")
    client.post(f"/api/bank/movements/{balance.id}/unlink")
    db.refresh(proformas["delta"])
    assert proformas["delta"].status == ProformaStatus.EMESSO
    assert proformas["delta"].paid_on is None
    assert movement(db, "DELTA ACCONTO").proforma_id == proformas["delta"].id


def test_same_amount_and_no_name_stays_in_doubt(client, db, proformas):
    # Two 2,440 proformas still open and a transfer without a name: neither.
    raw = b"Data;Importo;Descrizione\n04/04/2026;2.440,00;BONIFICO RIF 1234\n"
    result = client.post(
        "/api/bank/imports",
        json={"filename": "x.csv", "content_base64": base64.b64encode(raw).decode()},
    ).json()
    assert result["matched"] == 0
