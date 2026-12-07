import base64
from datetime import date
from decimal import Decimal

import pytest

from app.auth.models import Role
from app.bank.parser import StatementError, parse
from app.fic.models import Counterparty
from app.proforma.models import Proforma, ProformaStatus
from tests.helpers import create_user, log_in
from tests.test_contracts import contract_body, new_center

# A typical export: account header rows, ";" separator, a single signed amount,
# Italian numbers and dates, Windows-1252 encoding.
STATEMENT_ITALIAN = """Intestatario;EYESON SRL
IBAN;IT00X0000000000000000000000
Saldo contabile;10.000,00

Data contabile;Data valuta;Importo;Descrizione operazione
05/03/2026;05/03/2026;77.592,00;BONIFICO DA OPERATORE UNO SRL causale proforma marzo
06/03/2026;06/03/2026;-1.200,00;PAGAMENTO CANONE CENTRO
07/03/2026;07/03/2026;500,00;BONIFICO DA SCONOSCIUTO
;;;Saldo finale 92.236,00
""".encode("cp1252")

# Another format: debit/credit columns, "," separator, ISO dates.
STATEMENT_DEBIT_CREDIT = b"""Data,Descrizione,Dare,Avere
2026-03-05,Bonifico ricevuto,,1250.50
2026-03-06,Commissioni,2.00,
"""


def test_reads_italian_format():
    movements = parse(STATEMENT_ITALIAN)
    assert [(m.booking_date, m.amount) for m in movements] == [
        (date(2026, 3, 5), Decimal("77592.00")),
        (date(2026, 3, 6), Decimal("-1200.00")),
        (date(2026, 3, 7), Decimal("500.00")),
    ]
    assert movements[0].description.startswith("BONIFICO DA OPERATORE UNO")


def test_reads_debit_credit_columns():
    movements = parse(STATEMENT_DEBIT_CREDIT)
    assert [m.amount for m in movements] == [Decimal("1250.50"), Decimal("-2.00")]


def test_file_without_recognisable_columns():
    with pytest.raises(StatementError):
        parse(b"nome,cognome\nmario,rossi\n")


# --- API
# -------------------------------------------------------------------------


@pytest.fixture
def emitted_proforma(client, db):
    """An issued proforma of 77,592.00 euro for "Operatore Uno Srl"."""
    _, secret = create_user(db, "amm@esempio.it", Role.AMMINISTRAZIONE)
    log_in(client, "amm@esempio.it", secret)
    customer = Counterparty(fic_id=77, name="Operatore Uno Srl", is_supplier=False)
    db.add(customer)
    db.commit()
    center = new_center(client)
    contract = client.post(
        "/api/contracts",
        json=contract_body(center["id"], client_id=customer.id, operator_name="Operatore Uno"),
    ).json()
    proforma_id = client.post(f"/api/contracts/{contract['id']}/proforma", json={}).json()[0]["id"]
    proforma = db.get(Proforma, proforma_id)
    proforma.status = ProformaStatus.EMESSO  # as if it had been issued on FIC
    proforma.issue_date = date(2026, 3, 1)  # before the payments of the sample files
    db.commit()
    return proforma


def upload(client, raw: bytes, name="estratto.csv"):
    return client.post(
        "/api/bank/imports",
        json={"filename": name, "content_base64": base64.b64encode(raw).decode()},
    )


def test_import_matches_the_payment_to_the_proforma(client, db, emitted_proforma):
    result = upload(client, STATEMENT_ITALIAN).json()
    assert result == {"new_rows": 3, "duplicate_rows": 0, "matched": 1}
    db.refresh(emitted_proforma)
    assert emitted_proforma.status == ProformaStatus.PAGATO
    assert emitted_proforma.paid_on == date(2026, 3, 5)


def test_same_file_twice_no_duplicates(client, db, emitted_proforma):
    upload(client, STATEMENT_ITALIAN)
    again = upload(client, STATEMENT_ITALIAN).json()
    assert again == {"new_rows": 0, "duplicate_rows": 3, "matched": 0}


def test_manual_match_and_unlink(client, db, emitted_proforma):
    # A deposit without the right name in the reference: not matched
    # automatically.
    raw = b"Data;Importo;Descrizione\n10/03/2026;70.000,00;Acconto marzo\n"
    upload(client, raw)
    movement = client.get(
        "/api/bank/movements", params={"year": 2026, "only_unmatched_income": True}
    ).json()[0]
    assert movement["proforma_id"] is None

    linked = client.post(
        f"/api/bank/movements/{movement['id']}/link", json={"proforma_id": emitted_proforma.id}
    ).json()
    assert linked["match_method"] == "manuale"
    db.refresh(emitted_proforma)
    # 70,000 out of 77,592 is a deposit, the proforma is not paid yet.
    assert emitted_proforma.status == ProformaStatus.EMESSO

    client.post(f"/api/bank/movements/{movement['id']}/unlink")
    db.refresh(emitted_proforma)
    assert emitted_proforma.status == ProformaStatus.EMESSO
    assert emitted_proforma.paid_on is None


def test_outgoing_movement_is_not_matched(client, db, emitted_proforma):
    upload(client, STATEMENT_ITALIAN)
    outgoing = next(
        m
        for m in client.get("/api/bank/movements", params={"year": 2026}).json()
        if Decimal(m["amount"]) < 0
    )
    response = client.post(
        f"/api/bank/movements/{outgoing['id']}/link", json={"proforma_id": emitted_proforma.id}
    )
    assert response.status_code == 409


def test_invalid_or_too_large_file(client, db, emitted_proforma):
    assert upload(client, b"niente di utile qui").status_code == 400
    bad_base64 = client.post(
        "/api/bank/imports", json={"filename": "x.csv", "content_base64": "%%%"}
    )
    assert bad_base64.status_code == 400


def test_operator_role_cannot_see_the_bank_statement(client, db):
    _, secret = create_user(db, "op@esempio.it", Role.OPERATORE)
    log_in(client, "op@esempio.it", secret)
    assert client.get("/api/bank/movements", params={"year": 2026}).status_code == 403
