"""Year-end projections and Christmas markets: the numbers (ADR-0021)."""

from datetime import date
from decimal import Decimal

from app.attribution import projections
from app.attribution.engine import recompute
from app.attribution.projections import spread
from app.auth.models import Role
from app.contracts.models import (
    Contract,
    ContractKind,
    ContractPeriod,
    ContractStatus,
    Pricing,
    ShoppingCenter,
)
from app.fic.models import Counterparty, Direction, Document, DocumentLine
from tests.helpers import create_user, log_in

TODAY = date(2026, 11, 10)


def add(db, fic_id, direction, party, when, text, amount):
    doc = Document(
        fic_id=fic_id,
        direction=direction,
        doc_type="invoice" if direction == Direction.ISSUED else "expense",
        number=str(fic_id),
        document_date=when,
        counterparty=party,
        amount_net=Decimal(amount),
        amount_vat=Decimal("0"),
        amount_gross=Decimal(amount),
        lines=[DocumentLine(position=0, description=text, quantity=1, net_amount=Decimal(amount))],
    )
    db.add(doc)
    return doc


def contract(
    center,
    start,
    end,
    sale,
    cost,
    weeks,
    status=ContractStatus.FIRMATO,
    client=None,
    christmas=False,
):
    return Contract(
        shopping_center_id=center.id,
        operator_name="Operatore",
        client_id=client.id if client else None,
        kind=ContractKind.SPOT,
        status=status,
        start_date=start,
        end_date=end,
        periods=[
            ContractPeriod(
                position=0,
                label="Natale" if christmas else "Base",
                weeks=Decimal(weeks),
                pricing=Pricing.SETTIMANALE,
                purchase_price=Decimal(cost),
                sale_price=Decimal(sale),
                is_christmas=christmas,
            )
        ],
    )


def seed(db):
    center = ShoppingCenter(name="Lucerna", keywords="lucerna")
    client = Counterparty(name="Operatore", is_supplier=False, fic_id=11)
    db.add_all([center, client])
    db.flush()
    return center, client


def test_an_amount_is_split_across_months_by_days():
    parts = spread(Decimal("1000"), date(2025, 12, 15), date(2026, 1, 14))
    assert parts == {(2025, 12): Decimal("1000") * 17 / 31, (2026, 1): Decimal("1000") * 14 / 31}
    assert sum(parts.values()) == Decimal("1000")


def test_the_advance_is_not_counted_twice_with_the_contract(db):
    center, client = seed(db)
    # December 2025 invoice for the January 2026 rent: accrues to 2026.
    add(
        db,
        1,
        Direction.ISSUED,
        client,
        date(2025, 12, 20),
        "Locazione Lucerna dal 01/01/2026 al 31/01/2026",
        "1000",
    )
    # Contract from January to March: 13 weeks, sale 100 and cost 50 a week.
    db.add(contract(center, date(2026, 1, 1), date(2026, 3, 31), "100", "50", "13", client=client))
    db.commit()
    recompute(db)
    db.commit()

    data = projections.build(db, 2026, today=TODAY)
    assert data["actual"]["revenue"] == Decimal("1000.00")
    # January is already invoiced: February and March are left on the contract,
    # 59 days out of 90.
    assert data["contracts"]["revenue"] == Decimal("852.22")
    assert data["contracts"]["cost"] == Decimal("426.11")
    assert data["forecast_margin"] == Decimal("1000.00") + Decimal("852.22") - Decimal("426.11")
    # In 2025 the invoice does not count: it is the 2026 rent.
    assert projections.build(db, 2025, today=TODAY)["actual"]["revenue"] == Decimal("0.00")


def test_contract_across_two_years_is_split_between_the_years(client, db):
    center, _ = seed(db)
    # Market from 14/11/2025 to 11/01/2026 (59 days): 48 in 2025, 11 in 2026.
    db.add(
        contract(center, date(2025, 11, 14), date(2026, 1, 11), "1000", "400", "8", christmas=True)
    )
    db.commit()
    _, secret = create_user(db, "amm@esempio.it", Role.AMMINISTRAZIONE)
    log_in(client, "amm@esempio.it", secret)
    sale_2025 = Decimal(
        client.get("/api/forecast", params={"year": 2025}).json()[0]["totals"]["sale"]
    )
    sale_2026 = Decimal(
        client.get("/api/forecast", params={"year": 2026}).json()[0]["totals"]["sale"]
    )
    assert (sale_2025, sale_2026) == (Decimal("6508.47"), Decimal("1491.53"))
    assert sale_2025 + sale_2026 == Decimal("8000.00")

    season = projections.christmas(db, 2025)
    row = season["centers"][0]
    assert (row["signed"], row["pending"], row["revenue"], row["margin"]) == (
        1,
        0,
        Decimal("8000.00"),
        Decimal("4800.00"),
    )
    assert season["season"] == "2025/26"


def test_estimate_of_fixed_positions_without_a_contract(db):
    center, client = seed(db)
    landlord = Counterparty(name="Proprietà", is_supplier=True, fic_id=12)
    db.add(landlord)
    db.flush()
    # A whole year of monthly rents of 1000, up to 31/10/2026; costs 400 a
    # month.
    months = [(2025, m) for m in (11, 12)] + [(2026, m) for m in range(1, 11)]
    for n, (year, month) in enumerate(months):
        last = (date(year + (month == 12), month % 12 + 1, 1) - date.resolution).day
        period = f"dal 01/{month:02d}/{year} al {last}/{month:02d}/{year}"
        add(
            db,
            100 + n,
            Direction.ISSUED,
            client,
            date(year, month, 1),
            f"Locazione Lucerna {period}",
            "1000",
        )
        add(
            db,
            200 + n,
            Direction.RECEIVED,
            landlord,
            date(year, month, 1),
            f"Canone Lucerna {period}",
            "400",
        )
    db.commit()
    recompute(db)
    db.commit()

    data = projections.build(db, 2026, today=TODAY)
    # 10,000 euro in 304 days of 2026; 61 days to go, from 1/11 to 31/12.
    assert data["estimate"]["count"] == 1
    assert data["estimate"]["revenue"] == (Decimal("10000") / 304 * 61).quantize(Decimal("0.01"))
    # Cost like the center ratio: 40%.
    assert data["estimate"]["cost"] == (Decimal("10000") / 304 * 61 * Decimal("0.4")).quantize(
        Decimal("0.01")
    )


def test_fixed_costs_and_profit(client, db):
    seed(db)
    db.commit()
    _, secret = create_user(db, "amm@esempio.it", Role.AMMINISTRAZIONE)
    log_in(client, "amm@esempio.it", secret)
    # 4500 a month for the whole of 2026 and a one-off cost of 1000 (ADR-0022).
    cost = {
        "description": "Stipendi",
        "category_name": "Personale",
        "amount": "4500",
        "kind": "ricorrente",
        "frequency": "mensile",
        "start_date": "2026-01-01",
    }
    assert client.post("/api/costs", json=cost).status_code == 201
    once = {
        "description": "Revisione impianto",
        "category_name": "Ufficio",
        "amount": "1000",
        "kind": "occasionale",
        "start_date": "2026-06-15",
    }
    assert client.post("/api/costs", json=once).status_code == 201
    data = client.get("/api/projections", params={"year": 2026}).json()
    assert Decimal(data["fixed_costs"]) == Decimal("55000.00")
    assert Decimal(data["previous_fixed_costs"]) == Decimal("0.00")
    assert Decimal(data["net_profit"]) == Decimal(data["forecast_margin"]) - Decimal("55000")
    # No sync in the test database: the year and the two before it show as
    # never imported.
    assert data["missing_years"] == [2024, 2025, 2026]
    assert client.post("/api/costs", json={**cost, "amount": "-1"}).status_code == 422


def test_operator_role_cannot_see_the_projections(client, db):
    _, secret = create_user(db, "op@esempio.it", Role.OPERATORE)
    log_in(client, "op@esempio.it", secret)
    assert client.get("/api/projections", params={"year": 2026}).status_code == 403


def test_forecast_of_a_single_center(db):
    center, client = seed(db)
    other = ShoppingCenter(name="Ametista", keywords="ametista")
    db.add(other)
    db.flush()
    add(
        db,
        1,
        Direction.ISSUED,
        client,
        date(2026, 3, 1),
        "Locazione Lucerna dal 01/03/2026 al 31/03/2026",
        "1000",
    )
    add(
        db,
        2,
        Direction.ISSUED,
        client,
        date(2026, 3, 1),
        "Locazione Ametista dal 01/03/2026 al 31/03/2026",
        "400",
    )
    db.commit()
    recompute(db)
    db.commit()
    everything = projections.build(db, 2026, today=TODAY)
    only = projections.build(db, 2026, today=TODAY, center_id=other.id)
    assert everything["actual"]["revenue"] == Decimal("1400.00")
    assert only["actual"]["revenue"] == Decimal("400.00")
    assert [c["name"] for c in only["centers"]] == ["Ametista"]
    # Sales - purchases = margin.
    assert only["forecast_revenue"] - only["forecast_cost"] == only["forecast_margin"]


def test_christmas_without_contracts_uses_the_season_invoices(db):
    center, client = seed(db)
    add(
        db,
        1,
        Direction.ISSUED,
        client,
        date(2025, 11, 20),
        "Locazione Lucerna per Villaggio di Natale",
        "3000",
    )
    db.commit()
    recompute(db)
    db.commit()
    season = projections.christmas(db, 2025)
    row = season["centers"][0]
    assert (row["source"], row["forecast_margin"], row["margin"]) == (
        "fatture",
        Decimal("3000.00"),
        Decimal("0.00"),
    )
    assert season["forecast_margin"] == Decimal("3000.00")


def test_christmas_of_a_fixed_position_counts_only_the_christmas_weeks(db):
    # A yearly fixed position with 48 weeks at 900 and 4 Christmas weeks at
    # 1500 (cost 400 a week). Only the 4 Christmas weeks go into the Christmas
    # forecast, not the whole year; the extra is the same as in the forecasting
    # spreadsheet: 4 x (1500 - 900).
    center, _ = seed(db)
    db.add(
        Contract(
            shopping_center_id=center.id,
            operator_name="Fissa",
            kind=ContractKind.FISSO,
            status=ContractStatus.FIRMATO,
            start_date=date(2025, 1, 1),
            end_date=date(2025, 12, 31),
            periods=[
                ContractPeriod(
                    position=0,
                    label="Base",
                    weeks=Decimal("48"),
                    pricing=Pricing.SETTIMANALE,
                    purchase_price=Decimal("400"),
                    sale_price=Decimal("900"),
                ),
                ContractPeriod(
                    position=1,
                    label="Natale",
                    weeks=Decimal("4"),
                    pricing=Pricing.SETTIMANALE,
                    purchase_price=Decimal("400"),
                    sale_price=Decimal("1500"),
                    is_christmas=True,
                ),
            ],
        )
    )
    db.commit()
    row = projections.christmas(db, 2025)["centers"][0]
    assert (row["revenue"], row["cost"], row["margin"]) == (
        Decimal("6000.00"),
        Decimal("1600.00"),
        Decimal("4400.00"),
    )
    assert row["extra"] == Decimal("2400.00")
    assert row["forecast_margin"] == Decimal("4400.00")
