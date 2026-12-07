"""Fixed costs from payslips and F24 forms in PDF (ADR-0022).

The test PDFs are built here with fpdf2, with lines like the ones pypdf reads
from real documents (a payroll book and an F24 from the payroll intermediary).
People and tax codes are made up.
"""

import base64
from datetime import date
from decimal import Decimal

import pytest
from fpdf import FPDF
from sqlalchemy import select

from app.attribution import dashboard
from app.attribution.dashboard import Compare
from app.auth.models import Role
from app.costs import pdf_import
from app.costs.models import CostCategory, CostKind, FixedCost, Frequency
from tests.helpers import create_user, log_in


def pdf(*pages: list[str]) -> bytes:
    document = FPDF(format="A4")
    document.core_fonts_encoding = "windows-1252"
    document.set_font("helvetica", size=9)
    for lines in pages:
        document.add_page()
        for line in lines:
            document.cell(0, 5, line, new_x="LMARGIN", new_y="NEXT")
    return bytes(document.output())


def payslip(code: str, name: str, tax_code: str, net: str | None, period="Ottobre 2026"):
    lines = [
        "000015 SOCIETA DI PROVA SRL",
        period,
        f"{code} {name} {tax_code}",
        "* * Z00001 Retribuzione 30,00000 26,00000 GG 800,00",
        "Quota T.F.R. 60,00",
    ]
    if net:
        lines.append(f"{net} €")
    return lines


F24_PAGE_1 = [
    "MODELLO DI PAGAMENTO",
    "UNIFICATO",
    "Mod. F24",
    "Azienda 000015 Scadenza 16/11/2026 Cod.conto 000 Prog. 1 Pag. 1",
    "0 1 2 3 4 5 6 7 8 9 0",
    "500 00 50 00 + 450 00",
    "1704 0010 2026 50 00",
    "1001 0010 2026 500 00",
    "2.000 00 + 2.000 00",
    "6000 DM10 1234567890 10 2026 2.000 00",
    "30 00 + 30 00",
    "H 5 0 1 3847 0010 2026 30 00",
    "+",
    "2.480 00",
    "1 6 1 1 2 0 2 6",
]
F24_PAGE_2 = [
    "MODELLO DI PAGAMENTO",
    "Mod. F24",
    "Azienda 000015 Scadenza 16/11/2026 Cod.conto 000 Prog. 1 Pag. 2",
    "10 00 + 10 00",
    "F 2 0 5 3847 0010 2026 10 00",
    "10 00",
    "1 6 1 1 2 0 2 6",
]

ROSSI = payslip("0000006", "ROSSI MARIA", "RSSMRA90A41F205X", "900,00")
BIANCHI_1 = payslip("0000007", "BIANCHI LUCA", "BNCLCU85M01F205Z", None)
BIANCHI_2 = payslip("0000007", "BIANCHI LUCA", "BNCLCU85M01F205Z", "1.250,50")


def b64(raw: bytes) -> str:
    return base64.b64encode(raw).decode()


@pytest.fixture
def staff(client, db):
    _, secret = create_user(db, "amm@esempio.it", Role.AMMINISTRAZIONE)
    log_in(client, "amm@esempio.it", secret)


def test_payslip_net_per_person():
    # Bianchi spans two pages: the net is on the second.
    found = pdf_import.read(pdf(ROSSI, BIANCHI_1, BIANCHI_2))
    assert [(p.person, p.amount, p.month) for p in found] == [
        ("Rossi Maria", Decimal("900.00"), date(2026, 10, 1)),
        ("Bianchi Luca", Decimal("1250.50"), date(2026, 10, 1)),
    ]
    rossi = found[0]
    assert rossi.cost_date == date(2026, 10, 31)
    assert rossi.description == "Stipendio Rossi Maria"
    # The tax code is not kept in clear text.
    assert "RSSMRA" not in rossi.key
    assert "quota TFR (non inclusa) 60,00 €" in rossi.notes()


def test_payslip_without_net():
    with pytest.raises(pdf_import.ReadError, match="netto"):
        pdf_import.read(pdf(BIANCHI_1))


def test_f24_adds_up_the_pages_and_goes_to_the_month_before():
    [f24] = pdf_import.read(pdf(F24_PAGE_1, F24_PAGE_2))
    assert f24.amount == Decimal("2490.00")
    assert f24.due_date == date(2026, 11, 16)
    assert f24.month == date(2026, 10, 1)
    assert [(d.label, d.amount) for d in f24.details] == [
        ("Erario", Decimal("450.00")),
        ("INPS", Decimal("2000.00")),
        ("Tributi locali", Decimal("40.00")),
    ]


def test_f24_with_totals_that_do_not_add_up():
    wrong = [line if line != "2.480 00" else "2.480 01" for line in F24_PAGE_1]
    with pytest.raises(pdf_import.ReadError, match="non tornano"):
        pdf_import.read(pdf(wrong))


def test_wrong_files(client, staff):
    def preview(raw: bytes):
        return client.post(
            "/api/costs/imports/preview", json={"filename": "x.pdf", "content_base64": b64(raw)}
        )

    assert "non è un PDF" in preview(b"ciao").json()["detail"]
    assert "Non riconosco" in preview(pdf(["Una lettera qualsiasi"])).json()["detail"]
    assert preview(b"%PDF-1.7 rotto").status_code == 400


def test_import_without_duplicates(client, db, staff):
    raw = b64(pdf(ROSSI, BIANCHI_1, BIANCHI_2))
    items = client.post(
        "/api/costs/imports/preview", json={"filename": "lul.pdf", "content_base64": raw}
    ).json()
    assert [(i["person"], i["amount"], i["month"], i["imported"]) for i in items] == [
        ("Rossi Maria", "900.00", "2026-10", False),
        ("Bianchi Luca", "1250.50", "2026-10", False),
    ]
    # Only Rossi is imported, with a new name and group.
    body = {
        "filename": "lul.pdf",
        "content_base64": raw,
        "items": [
            {
                "index": 0,
                "description": "Stipendio Maria",
                "category_name": "Personale",
                "month": "2026-10",
            }
        ],
    }
    created = client.post("/api/costs/imports", json=body)
    assert created.status_code == 201, created.text
    cost = db.scalar(select(FixedCost))
    assert (cost.description, cost.amount, cost.kind, cost.start_date, cost.category.name) == (
        "Stipendio Maria",
        Decimal("900.00"),
        CostKind.OCCASIONALE,
        date(2026, 10, 31),
        "Personale",
    )

    # The same document does not become two costs.
    again = client.post(
        "/api/costs/imports/preview", json={"filename": "lul.pdf", "content_base64": raw}
    )
    assert [i["imported"] for i in again.json()] == [True, False]
    assert client.post("/api/costs/imports", json=body).status_code == 409
    assert db.query(FixedCost).count() == 1

    # The list shows where it comes from, and it weighs on the October margin.
    listed = client.get("/api/costs?year=2026").json()["costs"]
    assert listed[0]["source"] == "busta_paga"
    data = dashboard.build(db, date(2026, 10, 1), date(2026, 10, 31), Compare.NONE)
    assert data["kpi"]["fixed_cost"] == Decimal("900.00")


def test_warns_if_a_similar_cost_already_exists(client, db, staff):
    db.add(
        FixedCost(
            description="Stipendi",
            category=CostCategory(name="Personale"),
            amount=Decimal("3000"),
            kind=CostKind.RICORRENTE,
            frequency=Frequency.MENSILE,
            start_date=date(2026, 1, 27),
        )
    )
    db.commit()
    raw = b64(pdf(ROSSI))
    [item] = client.post(
        "/api/costs/imports/preview", json={"filename": "b.pdf", "content_base64": raw}
    ).json()
    assert "costo ricorrente «Stipendi»" in item["warning"]

    # A corrected payslip for the same month (different net): a warning.
    category = db.scalar(select(CostCategory)).id
    client.post(
        "/api/costs/imports",
        json={
            "filename": "b.pdf",
            "content_base64": raw,
            "items": [
                {
                    "index": 0,
                    "description": "Stipendio",
                    "category_id": category,
                    "month": "2026-10",
                }
            ],
        },
    )
    fixed = b64(pdf(payslip("0000006", "ROSSI MARIA", "RSSMRA90A41F205X", "905,00")))
    [item] = client.post(
        "/api/costs/imports/preview", json={"filename": "b.pdf", "content_base64": fixed}
    ).json()
    assert item["imported"] is False
    assert "con un importo diverso" in item["warning"]


def test_accounting_only(client, db):
    _, secret = create_user(db, "op@esempio.it", Role.OPERATORE)
    log_in(client, "op@esempio.it", secret)
    response = client.post(
        "/api/costs/imports/preview", json={"filename": "b.pdf", "content_base64": b64(pdf(ROSSI))}
    )
    assert response.status_code == 403
