"""Payments to collect and to make, matched to invoices (ADR-0009).

The case to avoid at all costs: an operator with two open invoices on two
centers pays an amount for center A and the system puts it on B.
"""

import base64
from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import select

from app.attribution.engine import recompute
from app.auth.models import Role
from app.bank.models import BankMovement
from app.contracts.models import ShoppingCenter
from app.fic.models import Counterparty, Direction, Document, DocumentLine, FicProforma
from tests.helpers import create_user, log_in


def document(db, direction, number, party, when, gross, text, **extra):
    doc = Document(
        fic_id=abs(hash((direction, number))) % 10**9,
        direction=direction,
        doc_type="invoice" if direction == Direction.ISSUED else "expense",
        number=number,
        document_date=when,
        counterparty=party,
        amount_net=Decimal(gross),
        amount_vat=Decimal("0"),
        amount_gross=Decimal(gross),
        lines=[DocumentLine(position=0, description=text, quantity=1, net_amount=Decimal(gross))],
        **extra,
    )
    db.add(doc)
    return doc


@pytest.fixture
def data(client, db):
    _, secret = create_user(db, "amm@esempio.it", Role.AMMINISTRAZIONE)
    log_in(client, "amm@esempio.it", secret)
    db.add_all(
        [
            ShoppingCenter(name="Lucerna", keywords="lucerna"),
            ShoppingCenter(name="Centroluce", keywords="centroluce"),
        ]
    )
    aurora = Counterparty(name="Gelateria Aurora Srl", fic_id=1)
    boreale = Counterparty(name="Profumi Boreale Srl", fic_id=2)
    cometa = Counterparty(name="Cover Cometa Srl", fic_id=3)
    fornitore = Counterparty(name="Pulizie Delta Srl", fic_id=4, is_supplier=True)
    db.add_all([aurora, boreale, cometa, fornitore])
    march = date(2026, 3, 1)
    found = {
        # Two identical invoices from the same operator, on two centers.
        "a": document(db, Direction.ISSUED, "10/A", aurora, march, "1000", "Spazio Lucerna"),
        "b": document(db, Direction.ISSUED, "11/A", aurora, march, "1000", "Spazio Centroluce"),
        # Invoice born from FIC proforma 900: the proforma no longer counts.
        "c": document(
            db,
            Direction.ISSUED,
            "12/A",
            cometa,
            march,
            "732",
            "Spazio Lucerna",
            original_proforma_fic_id=900,
        ),
        # Paid according to FIC: nothing to collect.
        "d": document(
            db, Direction.ISSUED, "13/A", cometa, march, "500", "Spazio", fic_paid=Decimal("500")
        ),
        # An expense to pay, and an old one from before the loaded movements.
        "e": document(db, Direction.RECEIVED, "FT-9", fornitore, march, "610", "Pulizie marzo"),
        "old": document(
            db, Direction.RECEIVED, "FT-1", fornitore, date(2025, 6, 1), "610", "Pulizie giugno"
        ),
    }
    found["p"] = FicProforma(
        fic_id=800,
        number="5",
        document_date=march,
        counterparty=boreale,
        amount_gross=Decimal("500"),
        due_date=date(2026, 3, 15),
    )
    found["q"] = FicProforma(
        fic_id=900,
        number="6",
        document_date=march,
        counterparty=cometa,
        amount_gross=Decimal("732"),
    )
    db.add_all([found["p"], found["q"]])
    db.commit()
    recompute(db, 2026)
    db.commit()
    return found


def upload(client, lines: list[str]) -> dict:
    raw = ("Data;Importo;Descrizione\n" + "\n".join(lines) + "\n").encode("cp1252")
    response = client.post(
        "/api/bank/imports",
        json={"filename": "aprile.csv", "content_base64": base64.b64encode(raw).decode()},
    )
    assert response.status_code == 201, response.text
    return response.json()


def movement(db, text: str) -> BankMovement:
    return db.scalar(select(BankMovement).where(BankMovement.description.contains(text)))


def items(client, side: str) -> dict[str, dict]:
    data = client.get("/api/bank/open-items", params={"side": side}).json()
    return {item["number"]: item for item in data["items"]}


def test_lists_to_collect_and_to_pay(client, data):
    upload(client, ["01/04/2026;10,00;BONIFICO DI PROVA"])
    incoming = items(client, "in")
    # 13/A is paid on FIC; proforma 6 is already invoice 12/A.
    assert sorted(incoming) == ["10/A", "11/A", "12/A", "5"]
    assert incoming["10/A"]["centers"] == ["Lucerna"]
    assert incoming["5"]["kind"] == "proforma"
    # The June 2025 expense is older than the loaded movements (minus two
    # months).
    assert sorted(items(client, "out")) == ["FT-9"]


def test_same_operator_two_centers_never_guessed(client, db, data):
    result = upload(
        client,
        [
            # Names the operator but not the center: two possible invoices,
            # nothing.
            "02/04/2026;1.000,00;BONIFICO DA GELATERIA AURORA CANONE",
            # Names the center: it is the Lucerna invoice.
            "03/04/2026;1.000,00;BONIFICO GELATERIA AURORA LUCERNA APRILE",
        ],
    )
    assert result["matched"] == 1
    assert movement(db, "AURORA CANONE").document_id is None
    assert movement(db, "AURORA LUCERNA").document_id == data["a"].id
    left = items(client, "in")
    assert "10/A" not in left
    assert left["11/A"]["left"] == "1000.00"


def test_number_in_reference_deposit_and_expenses(client, db, data):
    result = upload(
        client,
        [
            # The invoice number decides even between two identical ones.
            "02/04/2026;1.000,00;BONIFICO SALDO FATTURA N. 11 AURORA",
            # Deposit naming a single open document: proforma 5.
            "03/04/2026;200,00;BONIFICO PROFUMI BOREALE ACCONTO",
            # Proforma 6 became invoice 12/A: the payment goes there.
            "04/04/2026;732,00;BONIFICO PF 6 COVER COMETA",
            # Outgoing: the supplier expense.
            "05/04/2026;-610,00;SDD PULIZIE DELTA FT 9",
        ],
    )
    assert result["matched"] == 4
    assert movement(db, "FATTURA N. 11").document_id == data["b"].id
    assert movement(db, "BOREALE ACCONTO").fic_proforma_id == data["p"].id
    assert movement(db, "COVER COMETA").document_id == data["c"].id
    assert movement(db, "PULIZIE DELTA").document_id == data["e"].id
    left = items(client, "in")
    assert left["5"]["paid"] == "200.00"
    assert left["5"]["left"] == "300.00"
    assert "12/A" not in left
    assert items(client, "out") == {}

    # Proforma 5 becomes an invoice: the deposit already received counts for
    # it.
    document(
        db,
        Direction.ISSUED,
        "20/A",
        data["p"].counterparty,
        date(2026, 4, 10),
        "500",
        "Spazio",
        original_proforma_fic_id=800,
    )
    db.commit()
    left = items(client, "in")
    assert "5" not in left
    assert (left["20/A"]["paid"], left["20/A"]["left"]) == ("200.00", "300.00")


def test_manual_match_with_the_candidates(client, db, data):
    upload(client, ["02/04/2026;1.000,00;BONIFICO DA GELATERIA AURORA CANONE"])
    payment = movement(db, "AURORA CANONE")
    found = client.get(f"/api/bank/movements/{payment.id}/candidates").json()
    # First the two invoices of the named operator, with the right amount.
    assert [c["number"] for c in found[:2]] == ["10/A", "11/A"]

    linked = client.post(f"/api/bank/movements/{payment.id}/link", json={"item": found[1]["key"]})
    assert linked.status_code == 200
    assert linked.json()["match_label"] == "Fattura n. 11/A · Gelateria Aurora Srl"
    # Already matched: a second match is rejected.
    again = client.post(f"/api/bank/movements/{payment.id}/link", json={"item": found[0]["key"]})
    assert again.status_code == 409

    assert client.post(f"/api/bank/movements/{payment.id}/unlink").status_code == 200
    db.refresh(payment)
    assert payment.matched is False

    # More than what is left, or an item that does not exist: rejected.
    small = f"spesa:{data['e'].id}"
    refused = client.post(f"/api/bank/movements/{payment.id}/link", json={"item": small})
    assert refused.status_code == 409
    both = client.post(
        f"/api/bank/movements/{payment.id}/link", json={"item": small, "proforma_id": 1}
    )
    assert both.status_code == 400


def test_referenced_number_that_is_not_open_does_not_fall_back(client, db, data):
    # The reference quotes FT 1 (older than the loaded movements): it does not
    # become a deposit on FT 9 from the same supplier.
    result = upload(
        client,
        [
            "01/04/2026;10,00;BONIFICO DI PROVA",
            "02/04/2026;-305,00;PAGAMENTO PULIZIE DELTA FT 1",
        ],
    )
    assert result["matched"] == 0
    assert items(client, "out")["FT-9"]["left"] == "610.00"
