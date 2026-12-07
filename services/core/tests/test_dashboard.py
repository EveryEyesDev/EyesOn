"""Dashboard over any period, with the comparison (ADR-0021)."""

from datetime import date
from decimal import Decimal

from app.attribution import dashboard
from app.attribution.dashboard import Compare, compare_range, month_starts
from app.attribution.engine import recompute
from app.auth.models import Role
from app.contracts.models import ShoppingCenter
from app.fic.models import Counterparty, Direction, Document, DocumentLine, SyncRun
from tests.helpers import create_user, log_in


def add(db, fic_id, direction, party, when, *lines):
    doc = Document(
        fic_id=fic_id,
        direction=direction,
        doc_type="invoice" if direction == Direction.ISSUED else "expense",
        document_date=when,
        counterparty=party,
        amount_net=sum(Decimal(a) for _, a in lines),
        amount_vat=Decimal("0"),
        amount_gross=sum(Decimal(a) for _, a in lines),
        lines=[
            DocumentLine(position=i, description=t, quantity=1, net_amount=Decimal(a))
            for i, (t, a) in enumerate(lines)
        ],
    )
    db.add(doc)
    return doc


def seed(db):
    lucerna = ShoppingCenter(name="Lucerna", keywords="lucerna")
    operator = Counterparty(name="Operatore Uno", is_supplier=False)
    landlord = Counterparty(name="Proprietà", is_supplier=True)
    db.add_all([lucerna, operator, landlord])
    db.flush()
    # October 2024 and 2025, March 2026: one rent and one cost each.
    for n, (when, sale, cost) in enumerate(
        [
            (date(2024, 10, 15), "1000", "600"),
            (date(2025, 10, 15), "1500", "700"),
            (date(2026, 3, 10), "2000", "900"),
        ]
    ):
        add(db, n * 10 + 1, Direction.ISSUED, operator, when, ("Postazione Lucerna", sale))
        add(db, n * 10 + 2, Direction.RECEIVED, landlord, when, ("Canone Lucerna", cost))
    db.commit()
    recompute(db)
    db.commit()
    return lucerna


def test_comparison_periods():
    start, end = date(2025, 10, 9), date(2026, 12, 3)
    assert compare_range(start, end, Compare.YEAR) == (date(2024, 10, 9), date(2025, 12, 3))
    # 421 days right before.
    assert compare_range(start, end, Compare.PREVIOUS) == (date(2024, 8, 14), date(2025, 10, 8))
    assert compare_range(start, end, Compare.NONE) is None
    # 29 February becomes the 28th.
    assert compare_range(date(2024, 2, 29), date(2024, 3, 1), Compare.YEAR)[0] == date(2023, 2, 28)
    assert month_starts(date(2025, 11, 20), date(2026, 1, 5)) == [
        date(2025, 11, 1),
        date(2025, 12, 1),
        date(2026, 1, 1),
    ]


def test_period_across_two_years_with_comparison(db):
    seed(db)
    data = dashboard.build(
        db, date(2025, 10, 9), date(2026, 12, 3), Compare.YEAR, today=date(2026, 12, 3)
    )
    kpi = data["kpi"]
    # October 2025 and March 2026.
    assert (kpi["revenue"], kpi["cost"], kpi["margin"]) == (
        Decimal("3500"),
        Decimal("1600"),
        Decimal("1900"),
    )
    # The comparison (09/10/2024 - 03/12/2025) takes October 2024 and October
    # 2025.
    assert (kpi["previous_revenue"], kpi["previous_margin"]) == (Decimal("2500"), Decimal("1200"))
    assert data["centers"][0]["previous_margin"] == Decimal("1200")
    assert data["operators"][0]["previous_margin"] == Decimal("1200.00")

    months = {m["month"]: m for m in data["months"]}
    assert len(data["months"]) == 15
    assert months["2025-10"]["margin"] == Decimal("800")
    assert months["2025-10"]["previous_margin"] == Decimal("400")
    # October 2025 starts on the 9th: not a whole month. November is whole.
    assert months["2025-10"]["partial"] is True
    assert months["2025-11"]["partial"] is False
    assert months["2026-12"]["partial"] is True


def test_years_never_imported_in_the_period_or_the_comparison(db):
    seed(db)
    # 2025 and 2026 imported; 2024 not, a 2023 sync failed.
    db.add_all(
        [
            SyncRun(year=2025, status="ok"),
            SyncRun(year=2026, status="ok"),
            SyncRun(year=2023, status="error"),
        ]
    )
    db.commit()
    today = date(2026, 6, 1)
    # 2026 against 2025: everything imported.
    data = dashboard.build(db, date(2026, 1, 1), date(2026, 12, 31), Compare.YEAR, today=today)
    assert data["missing_years"] == []
    # 2025 against 2024: the comparison does not hold.
    data = dashboard.build(db, date(2025, 1, 1), date(2025, 12, 31), Compare.YEAR, today=today)
    assert data["missing_years"] == [2024]
    # Without comparison only the period counts; future years are not imported.
    data = dashboard.build(db, date(2023, 6, 1), date(2027, 3, 1), Compare.NONE, today=today)
    assert data["missing_years"] == [2023, 2024]


def test_without_comparison(db):
    seed(db)
    data = dashboard.build(db, date(2026, 1, 1), date(2026, 12, 31), Compare.NONE)
    assert data["kpi"]["previous_margin"] is None
    assert data["compare_start"] is None
    assert all(m["previous_margin"] is None for m in data["months"])


def test_api_free_period_and_whole_period(client, db):
    seed(db)
    _, secret = create_user(db, "amm@esempio.it", Role.AMMINISTRAZIONE)
    log_in(client, "amm@esempio.it", secret)
    data = client.get(
        "/api/dashboard", params={"start": "2020-01-01", "end": "2026-12-31", "compare": "nessuno"}
    ).json()
    # "Whole period" starts from the year of the first document, not from 2020.
    assert data["start"] == "2024-01-01"
    assert Decimal(data["kpi"]["revenue"]) == Decimal("4500")
    wrong = client.get("/api/dashboard", params={"start": "2026-02-01", "end": "2026-01-01"})
    assert wrong.status_code == 422
    assert client.get("/api/dashboard", params={"compare": "boh"}).status_code == 422


def test_operator_with_two_records_and_one_only(db):
    seed(db)
    twin = Counterparty(name="Operatore Uno", is_supplier=False)
    db.add(twin)
    db.flush()
    add(db, 99, Direction.ISSUED, twin, date(2026, 3, 20), ("Postazione Lucerna", "500"))
    db.commit()
    recompute(db)
    data = dashboard.build(db, date(2026, 1, 1), date(2026, 12, 31), Compare.NONE)
    assert [o["name"] for o in data["operators"]] == ["Operatore Uno"]
    assert data["operators"][0]["revenue"] == Decimal("2500")
