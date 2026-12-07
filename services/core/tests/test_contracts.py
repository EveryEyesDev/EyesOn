from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import select

from app.auth.models import Role
from app.contracts.calc import contract_totals, is_temporary
from app.contracts.models import (
    Contract,
    ContractKind,
    ContractPeriod,
    ContractStatus,
    Pricing,
)
from app.contracts.pdf import render_text
from tests.helpers import create_user, log_in

# --- Spreadsheet calculations (rows modelled on the old spreadsheet)
# ----------


def period(label, weeks, purchase, sale, *, christmas=False, pricing=Pricing.SETTIMANALE):
    return ContractPeriod(
        position=0,
        label=label,
        weeks=Decimal(weeks),
        pricing=pricing,
        purchase_price=Decimal(purchase),
        sale_price=Decimal(sale),
        is_christmas=christmas,
    )


def test_fixed_position_with_christmas_like_the_spreadsheet():
    # LUCERNA, a fixed position: 48 weeks at 1200, 4 Christmas weeks at 1500,
    # purchase 400 a week over all 52.
    contract = Contract(
        kind=ContractKind.FISSO,
        periods=[period("Base", 48, 400, 1200), period("Natale", 4, 400, 1500, christmas=True)],
    )
    totals = contract_totals(contract)
    assert totals.cost == Decimal("20800.00")  # cost column
    assert totals.sale == Decimal("63600.00")  # sale columns
    assert totals.margin == Decimal("42800.00")  # profit column
    assert totals.christmas_extra == Decimal("1200.00")  # Christmas extra: 4 x (1500 - 1200)
    assert not is_temporary(contract)


def test_christmas_spot_like_the_spreadsheet():
    # LUCERNA, a spot: 4 weeks at 900 and 4 Christmas weeks at 1700, purchase
    # 450.
    contract = Contract(
        kind=ContractKind.SPOT,
        periods=[period("Base", 4, 450, 900), period("Natale", 4, 450, 1700, christmas=True)],
    )
    totals = contract_totals(contract)
    assert totals.cost == Decimal("3600.00")
    assert totals.sale == Decimal("10400.00")
    assert totals.margin == Decimal("6800.00")
    # For spots the Christmas extra is the whole profit (summary sheet).
    assert totals.christmas_extra == Decimal("6800.00")
    assert is_temporary(contract)


def test_lump_sum_hut_like_the_spreadsheet():
    # VALMORA, a Christmas hut: 7 weeks, purchase 2200 + 300 lump sum, sale 5200.
    contract = Contract(
        kind=ContractKind.MERCATINO,
        periods=[period("Casetta", 7, 2500, 5200, christmas=True, pricing=Pricing.A_CORPO)],
    )
    totals = contract_totals(contract)
    assert totals.cost == Decimal("2500.00")
    assert totals.margin == Decimal("2700.00")
    assert totals.christmas_extra == Decimal("2700.00")


def test_fixed_under_a_year_counts_as_temporary():
    # LUCERNA, fixed but only 29 weeks -> counts among the spots.
    contract = Contract(kind=ContractKind.FISSO, periods=[period("Base", 29, 400, 900)])
    assert is_temporary(contract)


# --- Template placeholders: no injection
# -----------------------------------------


def test_unknown_placeholders_and_python_formatting_stay_text():
    template = "Operatore: [operatore] [Segreto] {{operatore}} {0.__class__} [Data inizio]"
    text = render_text(template, {"operatore": "Mario"})
    # Case does not matter; whatever is unknown or has no value stays as it is.
    assert text == "Operatore: Mario [Segreto] {{operatore}} {0.__class__} [Data inizio]"


# --- API
# -------------------------------------------------------------------------


def staff(client, db, role=Role.AMMINISTRAZIONE):
    _, secret = create_user(db, f"{role.value}@esempio.it", role)
    log_in(client, f"{role.value}@esempio.it", secret)


def new_center(client, name="Lucerna", keywords=" Lucerna | castelvivo|lucerna "):
    response = client.post(
        "/api/centers", json={"name": name, "city": "Castelvivo", "keywords": keywords}
    )
    assert response.status_code == 201, response.text
    return response.json()


def contract_body(center_id, **changes):
    today = date.today()
    body = {
        "shopping_center_id": center_id,
        "operator_name": "Operatore Uno",
        "operator_email": "Firma@Operatore.it",
        "kind": "fisso",
        "location": "Isola centrale",
        "start_date": str(today.replace(month=1, day=1)),
        "end_date": str(today.replace(month=12, day=31)),
        "periods": [
            {"label": "Base", "weeks": "48", "purchase_price": "400", "sale_price": "1200"},
            {
                "label": "Natale",
                "weeks": "4",
                "purchase_price": "400",
                "sale_price": "1500",
                "is_christmas": True,
            },
        ],
    }
    body.update(changes)
    return body


def test_center_keywords_are_cleaned_and_name_is_unique(client, db):
    staff(client, db)
    center = new_center(client)
    # Lowercase, trimmed and without duplicates.
    assert center["keywords"] == "lucerna|castelvivo"
    duplicate = client.post("/api/centers", json={"name": "Lucerna"})
    assert duplicate.status_code == 409


def test_create_contract_with_totals(client, db):
    staff(client, db)
    center = new_center(client)
    response = client.post("/api/contracts", json=contract_body(center["id"]))
    assert response.status_code == 201, response.text
    contract = response.json()
    assert contract["status"] == "bozza"
    assert contract["operator_email"] == "firma@operatore.it"
    assert Decimal(contract["totals"]["margin"]) == Decimal("42800.00")
    assert client.get("/api/centers").json()[0]["contracts"] == 1


def test_dates_in_the_wrong_order_are_rejected(client, db):
    staff(client, db)
    center = new_center(client)
    body = contract_body(center["id"], start_date="2026-12-31", end_date="2026-01-01")
    assert client.post("/api/contracts", json=body).status_code == 422


def test_negative_amounts_are_rejected(client, db):
    staff(client, db)
    center = new_center(client)
    body = contract_body(center["id"])
    body["periods"][0]["sale_price"] = "-10"
    assert client.post("/api/contracts", json=body).status_code == 422


def test_signed_contract_cannot_be_changed(client, db):
    staff(client, db)
    center = new_center(client)
    contract_id = client.post("/api/contracts", json=contract_body(center["id"])).json()["id"]
    db.get(Contract, contract_id).status = ContractStatus.FIRMATO
    db.commit()

    response = client.put(f"/api/contracts/{contract_id}", json=contract_body(center["id"]))
    assert response.status_code == 409
    # "firmato" cannot even be set by hand: only the e-signature does it.
    signed = client.post(f"/api/contracts/{contract_id}/status", json={"status": "firmato"})
    assert signed.status_code == 422


def test_contract_pdf_from_the_default_template(client, db):
    staff(client, db)
    center = new_center(client)
    contract_id = client.post("/api/contracts", json=contract_body(center["id"])).json()["id"]

    templates = client.get("/api/contract-templates").json()
    assert len(templates) == 1  # inserted by the migration

    response = client.get(f"/api/contracts/{contract_id}/pdf")
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/pdf"
    assert response.content.startswith(b"%PDF")


def test_spots_visible_to_the_operator_role_too(client, db):
    staff(client, db)
    center = new_center(client)
    today = date.today()
    spot = contract_body(
        center["id"],
        kind="spot",
        start_date=str(today),
        end_date=str(today + timedelta(days=28)),
        periods=[{"label": "Spot", "weeks": "4", "purchase_price": "500", "sale_price": "1000"}],
    )
    client.post("/api/contracts", json=spot)
    client.post("/api/contracts", json=contract_body(center["id"]))  # fixed: not a spot
    client.post("/api/auth/logout")

    staff(client, db, Role.OPERATORE)
    spots = client.get("/api/spot").json()
    assert [s["kind"] for s in spots] == ["spot"]
    # The operator role sees spots but cannot touch contracts.
    assert client.get("/api/contracts").status_code == 403
    assert client.post("/api/contracts", json=spot).status_code == 403


def test_forecast_per_center(client, db):
    staff(client, db)
    lucerna = new_center(client)
    tarvo = new_center(client, "Tarvo", "tarvo")
    client.post("/api/contracts", json=contract_body(lucerna["id"]))
    client.post("/api/contracts", json=contract_body(lucerna["id"], operator_name="Due"))
    cancelled = client.post("/api/contracts", json=contract_body(tarvo["id"])).json()
    client.post(f"/api/contracts/{cancelled['id']}/status", json={"status": "annullato"})

    rows = client.get("/api/forecast", params={"year": date.today().year}).json()
    assert len(rows) == 1  # Tarvo's cancelled contract does not count
    assert rows[0]["contracts"] == 2
    assert Decimal(rows[0]["totals"]["margin"]) == Decimal("85600.00")
    assert db.scalar(select(Contract).where(Contract.id == cancelled["id"])).status == "annullato"
