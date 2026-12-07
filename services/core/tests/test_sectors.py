"""Sectors, positions and lines to review (ADR-0025)."""

from datetime import date
from decimal import Decimal

import pytest

from app.attribution import imports, positions
from app.attribution.engine import recompute
from app.attribution.models import CounterpartyRule, CounterpartySector, LineAllocation, Sector
from app.auth.models import Role
from app.contracts.models import ShoppingCenter
from app.fic.models import Counterparty, Direction, Document, DocumentLine
from tests.helpers import create_user, log_in


def add_document(db, number, direction, party, when, *lines, description=None):
    doc = Document(
        fic_id=int(number) + (0 if direction == Direction.ISSUED else 10_000),
        direction=direction,
        doc_type="invoice" if direction == Direction.ISSUED else "expense",
        number=str(number),
        document_date=when,
        counterparty=party,
        amount_net=sum(Decimal(a) for _, a in lines),
        amount_vat=Decimal("0"),
        amount_gross=sum(Decimal(a) for _, a in lines),
        description=description,
        lines=[
            DocumentLine(position=i, description=t, quantity=1, net_amount=Decimal(a))
            for i, (t, a) in enumerate(lines)
        ],
    )
    db.add(doc)
    return doc


def seed(db):
    """An VELLUTO operator in two centers all year, a June spot, a Christmas
    market, a Lucerna cost and a recharge.
    """
    lucerna = ShoppingCenter(name="Lucerna", keywords="lucerna")
    ametista = ShoppingCenter(name="Ametista", keywords="ametista")
    cosmetics = Sector(name="Cosmetica", keywords="velluto")
    jewels = Sector(name="Gioielleria", keywords="bijoux")
    velluto = Counterparty(name="Cosmetici Srl", is_supplier=False)
    spot = Counterparty(name="Spot Srl", is_supplier=False)
    xmas = Counterparty(name="Casette Srl", is_supplier=False)
    landlord = Counterparty(name="Proprietà", is_supplier=True)
    db.add_all([lucerna, ametista, cosmetics, jewels, velluto, spot, xmas, landlord])
    db.flush()

    number = 1
    # 13 four-week invoices, from 30/12/2024 to 28/12/2025.
    start = date(2024, 12, 30)
    for _ in range(13):
        end = date.fromordinal(start.toordinal() + 27)
        period = f"dal {start:%d/%m/%Y} al {end:%d/%m/%Y}"
        add_document(
            db,
            number,
            Direction.ISSUED,
            velluto,
            max(start, date(2025, 1, 2)),
            (f"LOCAZIONE EXPO TEMPORANEA espositiva VELLUTO presso Lucerna {period}", "1000"),
            (f"LOCAZIONE EXPO TEMPORANEA espositiva VELLUTO presso Ametista {period}", "500"),
        )
        number += 1
        start = date.fromordinal(end.toordinal() + 1)
    add_document(
        db,
        number,
        Direction.ISSUED,
        spot,
        date(2025, 5, 20),
        ("LOCAZIONE EXPO TEMPORANEA presso Lucerna dal 01/06/2025 al 28/06/2025", "2000"),
        ("SPESE DA NOI SOSTENUTE registrazione contratto", "300"),
    )
    add_document(
        db,
        number + 1,
        Direction.ISSUED,
        xmas,
        date(2025, 10, 30),
        ("ACCONTO PER BLOCCO POSTAZIONE presso Lucerna per Villaggio di Natale", "1500"),
    )
    add_document(
        db,
        number + 2,
        Direction.RECEIVED,
        landlord,
        date(2025, 3, 1),
        ("Centro commerciale LUCERNA corrispettivo", "6000"),
    )
    db.commit()
    recompute(db, 2025)
    db.commit()
    return lucerna, ametista, cosmetics, jewels, velluto, spot


def staff_login(client, db):
    _, secret = create_user(db, "amm@esempio.it", Role.AMMINISTRAZIONE)
    log_in(client, "amm@esempio.it", secret)


def test_fixed_temporary_and_christmas_positions(db):
    seed(db)
    found = {(p["operator"], p["center"]): p for p in positions.build(db, 2025)}
    fixed = found[("Cosmetici Srl", "Lucerna")]
    assert fixed["kind"] == positions.PositionKind.FISSO
    assert fixed["brand"] == "velluto"
    assert fixed["sector"] == "Cosmetica"
    assert fixed["amount"] == Decimal("13000")
    # Same brand in the other center: another position, with its own amount.
    assert found[("Cosmetici Srl", "Ametista")]["amount"] == Decimal("6500")
    spot = found[("Spot Srl", "Lucerna")]
    assert spot["kind"] == positions.PositionKind.TEMPORANEO
    assert (spot["start"], spot["end"], spot["days"]) == (date(2025, 6, 1), date(2025, 6, 28), 28)
    # The recharge is not rent: it does not go into the position.
    assert spot["amount"] == Decimal("2000")
    assert found[("Casette Srl", "Lucerna")]["kind"] == positions.PositionKind.NATALE


def test_dashboard_keeps_recharges_apart_and_shows_sectors(client, db):
    staff_login(client, db)
    seed(db)
    data = client.get("/api/dashboard", params={"year": 2025}).json()
    assert Decimal(data["kpi"]["revenue"]) == Decimal("23000")
    assert Decimal(data["kpi"]["other_revenue"]) == Decimal("300")
    lucerna = next(c for c in data["centers"] if c["name"] == "Lucerna")
    assert Decimal(lucerna["revenue"]) == Decimal("16500")
    assert Decimal(lucerna["other_revenue"]) == Decimal("300")
    sectors = {s["name"]: s for s in data["sectors"]}
    assert Decimal(sectors["Cosmetica"]["revenue"]) == Decimal("19500")
    # Cosmetics makes 13000 out of Lucerna's 16500: it takes that share of the
    # 6000.
    assert Decimal(sectors["Cosmetica"]["cost_share"]) == Decimal("4727.27")
    assert Decimal(sectors["Senza merceologia"]["revenue"]) == Decimal("3500")


def test_sector_chosen_once_for_the_operator(client, db):
    staff_login(client, db)
    _, _, _, jewels, _, spot = seed(db)
    operators = {
        o["name"]: o for o in client.get("/api/sectors/operators", params={"year": 2025}).json()
    }
    assert operators["Spot Srl"]["lines_without_sector"] == 1
    response = client.put(f"/api/sectors/operators/{spot.id}", json={"sector_id": jewels.id})
    assert response.status_code == 204
    operators = {
        o["name"]: o for o in client.get("/api/sectors/operators", params={"year": 2025}).json()
    }
    assert operators["Spot Srl"]["lines_without_sector"] == 0
    assert operators["Spot Srl"]["sector_id"] == jewels.id


def test_sectors_are_created_and_keywords_cleaned(client, db):
    staff_login(client, db)
    seed(db)
    created = client.post("/api/sectors", json={"name": "Vape", "keywords": " Nuvola | ZAP |zap"})
    assert created.status_code == 201
    assert created.json()["keywords"] == "nuvola|zap"
    assert client.post("/api/sectors", json={"name": "Vape"}).status_code == 409
    names = [s["name"] for s in client.get("/api/sectors").json()]
    assert names == ["Cosmetica", "Gioielleria", "Vape"]
    assert client.delete(f"/api/sectors/{created.json()['id']}").status_code == 204


def test_lines_to_review(client, db):
    staff_login(client, db)
    seed(db)
    rows = client.get("/api/attribution/review", params={"year": 2025}).json()
    problems = {r["description"][:40]: r["problems"] for r in rows}
    assert problems["ACCONTO PER BLOCCO POSTAZIONE presso Luc"] == ["senza merceologia"]
    assert problems["LOCAZIONE EXPO TEMPORANEA presso Lucerna"] == ["senza merceologia"]


def test_positions_filtered_by_type(client, db):
    staff_login(client, db)
    seed(db)
    rows = client.get("/api/positions", params={"year": 2025, "kind": "natale"}).json()
    assert [r["operator"] for r in rows] == ["Casette Srl"]


def test_no_rule_for_an_operator_in_several_centers(client, db):
    staff_login(client, db)
    _, ametista, _, _, velluto, _ = seed(db)
    loose = add_document(db, 99, Direction.ISSUED, velluto, date(2025, 7, 1), ("Conguaglio", "50"))
    db.commit()
    response = client.post(
        "/api/attribution/assign",
        json={"document_id": loose.id, "shopping_center_id": ametista.id, "remember": True},
    )
    assert response.status_code == 409
    assert db.query(CounterpartyRule).count() == 0


def test_loading_centers_from_csv(db, tmp_path):
    first = Counterparty(name="Proprietà Uno", is_supplier=True)
    second = Counterparty(name="Proprietà Uno bis", is_supplier=True)
    db.add_all([first, second])
    db.flush()
    path = tmp_path / "centri.csv"
    path.write_text(
        "﻿nome;citta;parole_chiave;fornitore\n"
        "Tarvo;Tarvo; Tarvo |tarvo;Proprietà Uno|Proprietà Uno bis\n"
        "Vela;Bologna;vela;Sconosciuto\n",
        encoding="utf-8",
    )
    report = imports.import_centers(db, imports.read_rows(path, imports.CENTER_COLUMNS))
    assert (report.created, report.updated) == (2, 0)
    assert report.warnings == ["Vela: fornitore 'Sconosciuto' non trovato"]
    tarvo = db.query(ShoppingCenter).filter_by(name="Tarvo").one()
    assert (tarvo.keywords, tarvo.supplier_id) == ("tarvo", first.id)
    # The second supplier becomes a rule on the same center.
    rule = db.query(CounterpartyRule).filter_by(counterparty_id=second.id).one()
    assert rule.shopping_center_id == tarvo.id


def test_loading_operator_sectors_from_csv(db, tmp_path):
    lucerna, _, _, jewels, _, spot = seed(db)
    # The same company with two FIC records: the sector goes to both.
    twin = Counterparty(name="Spot Srl", is_supplier=False)
    db.add(twin)
    db.flush()
    path = tmp_path / "operatori.csv"
    path.write_text(
        "operatore;merceologia\n"
        "Spot Srl;Cosmetica\n"
        "Spot Srl;Gioielleria\n"
        "Sconosciuto;Gioielleria\n"
        "Spot Srl;Inventata\n"
        "Proprietà;Gioielleria\n",
        encoding="utf-8",
    )
    report = imports.import_operator_sectors(db, imports.read_rows(path, imports.OPERATOR_COLUMNS))
    # The second row corrects the first: the last choice wins.
    assert (report.created, report.updated) == (2, 2)
    chosen = db.query(CounterpartySector).filter(
        CounterpartySector.counterparty_id.in_([spot.id, twin.id])
    )
    assert {c.sector_id for c in chosen} == {jewels.id}
    # A supplier is not an operator: it gets no sectors.
    assert report.warnings == [
        "operatore 'Sconosciuto' non trovato",
        "Spot Srl: merceologia 'Inventata' non trovata",
        "operatore 'Proprietà' non trovato",
    ]
    rent = (
        db.query(DocumentLine)
        .join(Document)
        .filter(Document.counterparty_id == spot.id, DocumentLine.description.like("LOCAZIONE%"))
        .one()
    )
    assert rent.sector_id == jewels.id
    # The sector does not move the line: it stays at Lucerna.
    centers = db.query(LineAllocation.shopping_center_id).filter_by(document_line_id=rent.id)
    assert {c for (c,) in centers} == {lucerna.id}


def test_csv_without_the_right_columns(tmp_path):
    path = tmp_path / "merceologie.csv"
    path.write_text("nome\nCosmetica\n", encoding="utf-8")
    with pytest.raises(imports.InvalidFile, match="parole_chiave"):
        imports.read_rows(path, imports.SECTOR_COLUMNS)


def test_deposit_and_refund_without_dates_go_with_the_nearest_contract():
    def row(start, end, amount, when):
        return positions.Row(start, end, False, Decimal(amount), when, None)

    rows = [
        row(date(2025, 11, 10), date(2026, 1, 6), "6100", date(2025, 11, 4)),
        # Deposit paid in August without dates: it goes with the contract that
        # starts afterwards.
        row(None, None, "1200", date(2025, 8, 8)),
        # Refund at the end of December: it falls inside the contract.
        row(None, None, "-1200", date(2025, 12, 23)),
    ]
    [stretch] = positions.stretches(rows)
    assert sum(r.amount for r in stretch.rows) == Decimal("6100")
    # From 10 November to 6 January, Christmas included: a market.
    assert positions.kind_of(stretch) == positions.PositionKind.NATALE


def test_refund_after_the_end_goes_with_the_contract_just_ended():
    def row(start, end, amount, when):
        return positions.Row(start, end, False, Decimal(amount), when, None)

    rows = [
        row(date(2025, 11, 28), date(2025, 12, 28), "1300", date(2025, 10, 3)),
        row(date(2026, 11, 27), date(2026, 12, 27), "1500", date(2026, 7, 6)),
        row(None, None, "-1300", date(2025, 12, 29)),
    ]
    first, second = positions.stretches(rows)
    assert sum(r.amount for r in first.rows) == Decimal("0")
    assert sum(r.amount for r in second.rows) == Decimal("1500")


def test_spot_marked_fixed_by_hand(client, db):
    # The invoices say 4 weeks, but the contract is yearly.
    staff_login(client, db)
    seed(db)
    spot = next(p for p in positions.build(db, 2025) if p["operator"] == "Spot Srl")
    body = {
        "counterparty_id": spot["counterparty_id"],
        "center_id": spot["center_id"],
        "brand": spot["brand"],
        "start": spot["start"].isoformat(),
        "kind": "fisso",
    }
    assert client.put("/api/positions/kind", json=body).status_code == 204
    fixed = client.get("/api/positions", params={"year": 2025, "kind": "fisso"}).json()
    moved = next(p for p in fixed if p["operator"] == "Spot Srl")
    assert moved["chosen"] is True
    # The same choice twice creates no duplicates.
    assert client.put("/api/positions/kind", json=body).status_code == 204

    # Back to automatic: it goes back among the spots.
    assert client.put("/api/positions/kind", json={**body, "kind": None}).status_code == 204
    again = next(p for p in positions.build(db, 2025) if p["operator"] == "Spot Srl")
    assert (again["kind"], again["chosen"]) == (positions.PositionKind.TEMPORANEO, False)

    # Christmas markets stay automatic.
    xmas = next(p for p in positions.build(db, 2025) if p["operator"] == "Casette Srl")
    client.put(
        "/api/positions/kind",
        json={
            "counterparty_id": xmas["counterparty_id"],
            "center_id": xmas["center_id"],
            "brand": xmas["brand"],
            "start": xmas["start"].isoformat() if xmas["start"] else None,
            "kind": "fisso",
        },
    )
    xmas = next(p for p in positions.build(db, 2025) if p["operator"] == "Casette Srl")
    assert xmas["kind"] == positions.PositionKind.NATALE

    missing = client.put("/api/positions/kind", json={**body, "center_id": 999})
    assert missing.status_code == 404
