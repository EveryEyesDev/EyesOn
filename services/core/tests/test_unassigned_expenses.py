"""Expenses without a center: e-invoice XML, overheads, exportable rules (ADR-0007)."""

from datetime import date
from decimal import Decimal

from sqlalchemy import select

from app.attribution import dashboard, rules_io
from app.attribution.dashboard import Compare
from app.attribution.engine import recompute
from app.attribution.imports import read_rows
from app.attribution.models import (
    CategoryRule,
    CounterpartyRule,
    DocumentAssignment,
    LineAllocation,
    Method,
)
from app.auth.models import Role
from app.contracts.models import ShoppingCenter
from app.fic.einvoice import extract_text, safe_url
from app.fic.models import Counterparty, Direction, Document, DocumentLine
from tests.helpers import create_user, log_in
from tests.test_fic import connect, fic, log_in_as, sync  # noqa: F401 (fixture)

XML = """<?xml version="1.0"?>
<!DOCTYPE x [<!ENTITY a "aaaaaaaaaa"><!ENTITY b "&a;&a;&a;&a;&a;">]>
<p:FatturaElettronica>
  <DatiContratto><RiferimentoNumeroLinea>1</RiferimentoNumeroLinea><IdDocumento>4426100317</IdDocumento></DatiContratto>
  <Causale>FATTURA</Causale>
  <Descrizione>Affitto spazio temporaneo Galleria</Descrizione>
  <Descrizione>Riga ausiliaria contenente informazioni tecniche e aggiuntive
  del documento</Descrizione>
  <AltriDatiGestionali><TipoDato>RigheDescr</TipoDato>
  <RiferimentoTesto>comm.le Corte Smeraldo dal 01.01.25 &amp; oltre &b;</RiferimentoTesto>
  </AltriDatiGestionali>
  <AltriDatiGestionali><TipoDato>AswRelStd</TipoDato>
  <RiferimentoTesto>Versione #Asw0102#</RiferimentoTesto></AltriDatiGestionali>
  <Allegati><Attachment>JVBERi0xLjQK</Attachment></Allegati>
</p:FatturaElettronica>"""


def test_useful_xml_text_without_expanding_entities():
    text = extract_text(XML)
    assert "contratto 4426100317" in text
    assert "comm.le Corte Smeraldo dal 01.01.25 & oltre &b;" in text
    # The technical lines, the version and the base64 attachment are not
    # needed.
    assert "Riga ausiliaria" not in text
    assert "Versione" not in text
    assert "JVBERi" not in text
    # The "bomb" entity stays text: no expansion.
    assert "aaaaaaaaaa" not in text


def test_allowed_attachment_addresses():
    assert safe_url("https://fic.s3.eu-west-1.amazonaws.com/expenses/1.xml?X-Amz-Signature=1")
    assert not safe_url("http://fic.s3.eu-west-1.amazonaws.com/1.xml")
    assert not safe_url("https://169.254.169.254/latest/meta-data")
    assert not safe_url("https://amazonaws.com.evil.example/1.xml")
    assert not safe_url("https://localhost/1.xml")


def test_sync_reads_the_xml_of_expenses_without_a_center(client, db, fic):  # noqa: F811
    center = ShoppingCenter(name="Gran Valmora", keywords="gran valmora|contratto 44261")
    db.add(center)
    db.commit()
    expense = fic.documents[("received_documents", "expense")][0]
    expense["e_invoice"] = True
    expense["items_list"] = [
        {"name": "Affitto spazio temporaneo Galleria", "qty": 1, "net_price": "600.00"}
    ]
    fic.attachments[expense["id"]] = XML

    log_in_as(client, db)
    connect(client, db)
    assert sync(client)["status"] == "ok"

    document = db.scalar(select(Document).where(Document.fic_id == expense["id"]))
    assert "contratto 4426100317" in document.einvoice_text
    assert document.einvoice_read_at is not None
    methods = {
        (a.shopping_center_id, a.method)
        for line in document.lines
        for a in db.scalars(
            select(LineAllocation).where(LineAllocation.document_line_id == line.id)
        )
    }
    # The contract code (property 44261) tells the center.
    assert methods == {(center.id, Method.KEYWORD)}

    # On the sync after the XML it is not downloaded again.
    downloads = len([c for c in fic.calls if c[1].endswith(".xml")])
    assert sync(client)["status"] == "ok"
    assert len([c for c in fic.calls if c[1].endswith(".xml")]) == downloads


def seed(db):
    lucerna = ShoppingCenter(name="Lucerna", keywords="lucerna")
    accountant = Counterparty(name="Studio Commercialista", is_supplier=True, fic_id=501)
    landlord = Counterparty(name="Gestore Unico", is_supplier=True, fic_id=502)
    db.add_all([lucerna, accountant, landlord])
    db.flush()

    def add(fic_id, party, text, amount):
        doc = Document(
            fic_id=fic_id,
            direction=Direction.RECEIVED,
            doc_type="expense",
            number=str(fic_id),
            document_date=date(2026, 3, 1),
            counterparty=party,
            amount_net=Decimal(amount),
            amount_vat=Decimal("0"),
            amount_gross=Decimal(amount),
            lines=[
                DocumentLine(position=0, description=text, quantity=1, net_amount=Decimal(amount))
            ],
        )
        db.add(doc)
        return doc

    bill = add(1, accountant, "Elaborazione dati contabilità", "1000")
    rent = add(2, landlord, "Canone spazio", "3000")
    db.commit()
    return lucerna, accountant, landlord, bill, rent


def staff(client, db):
    _, secret = create_user(db, "amm@esempio.it", Role.AMMINISTRAZIONE)
    log_in(client, "amm@esempio.it", secret)


def test_overheads_leave_the_queue(client, db):
    _, _, _, bill, rent = seed(db)
    staff(client, db)
    queue = client.get("/api/attribution/unassigned", params={"year": 2026}).json()
    assert {d["id"] for d in queue} == {bill.id, rent.id}

    response = client.post(
        "/api/attribution/assign",
        json={"document_id": bill.id, "shopping_center_id": None, "remember": True},
    )
    assert response.status_code == 204
    queue = client.get("/api/attribution/unassigned", params={"year": 2026}).json()
    assert [d["id"] for d in queue] == [rent.id]
    rules = client.get("/api/attribution/rules").json()
    assert rules == [
        {
            "id": rules[0]["id"],
            "counterparty": "Studio Commercialista",
            "shopping_center": "Spese generali",
            "year": None,
        }
    ]

    kpi = dashboard.build(db, date(2026, 1, 1), date(2026, 12, 31), Compare.NONE)["kpi"]
    assert kpi["overhead_cost"] == Decimal("1000")
    # Only the rent is left to assign.
    assert kpi["unattributed_cost"] == Decimal("3000")


def test_rules_to_file_and_back(db, tmp_path):
    lucerna, accountant, landlord, bill, rent = seed(db)
    db.add_all(
        [
            CounterpartyRule(counterparty_id=accountant.id, shopping_center_id=None),
            DocumentAssignment(document_id=rent.id, shopping_center_id=lucerna.id),
            CategoryRule(category="presidio", shopping_center_id=None),
        ]
    )
    db.commit()
    path = tmp_path / "regole.csv"
    assert rules_io.export_rules(db, path) == 3

    # A "new" database: the same invoices, no rules.
    for model in (CounterpartyRule, DocumentAssignment, CategoryRule):
        db.query(model).delete()
    db.commit()
    recompute(db)
    assert db.query(LineAllocation).count() == 0

    with path.open("a", encoding="utf-8") as handle:
        handle.write("fornitore;999;Sconosciuto;Lucerna\nspesa;2;Altro;Centro inventato\n")
    report = rules_io.import_rules(db, read_rows(path, set(rules_io.COLUMNS)))
    assert (report.created, report.updated) == (3, 0)
    assert report.warnings == [
        "fornitore 'Sconosciuto' (FIC 999) non trovato",
        "Altro: centro 'Centro inventato' non trovato",
    ]
    assert db.scalar(select(CounterpartyRule.shopping_center_id)) is None
    allocation = db.scalar(select(LineAllocation))
    assert (allocation.shopping_center_id, allocation.method) == (lucerna.id, Method.MANUAL)
