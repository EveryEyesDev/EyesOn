"""The attribution is repeatable (ADR-0007): the same documents and the same
configuration give the same shares, in any order and on any database. That is
what makes it possible to compare the local machine and the server.
"""

from datetime import date
from decimal import Decimal

from app.attribution import engine
from app.attribution.fingerprint import fingerprint
from app.attribution.models import CounterpartyRule, LineAllocation
from app.contracts.models import ShoppingCenter
from app.fic.models import Counterparty, Direction, Document, DocumentLine

INVOICES = [
    # (fic_id, direction, date, line text, amount)
    (1, Direction.ISSUED, date(2025, 3, 1), "Postazione Lucerna marzo", "1000"),
    (2, Direction.ISSUED, date(2025, 4, 1), "Postazione Ametista e Lucerna", "800"),
    (3, Direction.RECEIVED, date(2025, 4, 2), "Canone spazio Ametista", "500"),
    (4, Direction.RECEIVED, date(2026, 1, 10), "Servizio senza centro", "120"),
    (5, Direction.ISSUED, date(2026, 2, 1), "Postazione Lucerna febbraio", "900"),
]


def seed(db, order=INVOICES):
    db.add_all(
        [
            ShoppingCenter(name="Lucerna", keywords="lucerna"),
            ShoppingCenter(name="Ametista", keywords="ametista"),
        ]
    )
    client = Counterparty(name="Operatore Uno", is_supplier=False, fic_id=70)
    supplier = Counterparty(name="Fornitore Uno", is_supplier=True, fic_id=80)
    db.add_all([client, supplier])
    for fic_id, direction, day, text, amount in order:
        db.add(
            Document(
                fic_id=fic_id,
                direction=direction,
                doc_type="invoice" if direction == Direction.ISSUED else "expense",
                number=str(fic_id),
                document_date=day,
                counterparty=client if direction == Direction.ISSUED else supplier,
                amount_net=Decimal(amount),
                amount_vat=Decimal("0"),
                amount_gross=Decimal(amount),
                lines=[
                    DocumentLine(
                        position=0, description=text, quantity=1, net_amount=Decimal(amount)
                    )
                ],
            )
        )
    db.commit()


def wipe(db):
    for model in (
        LineAllocation,
        DocumentLine,
        Document,
        CounterpartyRule,
        Counterparty,
        ShoppingCenter,
    ):
        db.query(model).delete()
    db.commit()


def test_redoing_the_attribution_gives_the_same_result(db):
    seed(db)
    engine.recompute(db)
    first = fingerprint(db)
    engine.recompute(db)
    assert fingerprint(db) == first
    # Year by year (like the sync) or all together (like loading the
    # configuration): same result.
    engine.recompute(db, 2025)
    engine.recompute(db, 2026)
    assert fingerprint(db) == first


def test_same_data_in_another_order_same_fingerprint(db):
    seed(db)
    engine.recompute(db)
    first = fingerprint(db)
    # "Another database": the same data inserted in reverse, with other ids.
    wipe(db)
    seed(db, list(reversed(INVOICES)))
    engine.recompute(db)
    assert fingerprint(db) == first


def test_fingerprint_changes_when_a_match_changes(db):
    seed(db)
    engine.recompute(db)
    before = {y.year: y for y in fingerprint(db)}
    supplier = db.query(Counterparty).filter_by(is_supplier=True).one()
    lucerna = db.query(ShoppingCenter).filter_by(name="Lucerna").one()
    db.add(CounterpartyRule(counterparty_id=supplier.id, shopping_center_id=lucerna.id))
    db.commit()
    engine.recompute(db)
    after = {y.year: y for y in fingerprint(db)}
    # 2026 changes (the expense without a center goes to Lucerna), 2025 does
    # not: the per-year fingerprint says where to look.
    assert after[2026].digest != before[2026].digest
    assert after[2026].unassigned_cost == 0 and before[2026].unassigned_cost == Decimal("120")
    assert after[2025].digest == before[2025].digest


def test_totals_per_year(db):
    seed(db)
    engine.recompute(db)
    y2025 = next(y for y in fingerprint(db) if y.year == 2025)
    assert (y2025.documents, y2025.lines) == (3, 3)
    assert y2025.revenue == Decimal("1800") and y2025.cost == Decimal("500")
