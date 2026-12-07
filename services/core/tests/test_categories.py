"""FIC category on expenses: it only counts when the text says nothing."""

from datetime import date
from decimal import Decimal

from app.attribution.engine import is_overhead, load_rules, recompute
from app.attribution.models import CategoryRule, CounterpartyRule, LineAllocation, Method
from app.auth.models import Role
from app.contracts.models import ShoppingCenter
from app.fic.models import Counterparty, Direction, Document, DocumentLine
from tests.helpers import create_user, log_in

YEAR = 2025


def expense(db, number, party, category, *lines):
    doc = Document(
        fic_id=number,
        direction=Direction.RECEIVED,
        doc_type="expense",
        number=str(number),
        document_date=date(YEAR, 3, 1),
        counterparty=party,
        amount_net=sum(Decimal(a) for _, a in lines),
        amount_vat=Decimal("0"),
        amount_gross=sum(Decimal(a) for _, a in lines),
        category=category,
        lines=[
            DocumentLine(position=i, description=t, quantity=1, net_amount=Decimal(a))
            for i, (t, a) in enumerate(lines)
        ],
    )
    db.add(doc)
    return doc


def seed(db):
    centers = {
        name: ShoppingCenter(name=name, keywords=words)
        for name, words in [
            ("Lucerna", "lucerna"),
            ("Centro Lirio", "centro lirio|lirio"),
            ("Centroluce", "centroluce"),
            ("Gran Valmora", "gran valmora|valmora|via dei tigli"),
            ("Iperstore Valmora", "iperstore valmora|valmora"),
            ("Centro Collina", "centro collina|pratello"),
            ("Marina Bloom", "marina"),
        ]
    }
    # A company that manages several centers and a landlord with a single
    # center.
    manager = Counterparty(name="Gestioni Spa", is_supplier=True)
    mall = Counterparty(name="Mall Spa", is_supplier=True)
    db.add_all([*centers.values(), manager, mall])
    db.flush()
    return centers, manager, mall


def centers_of(db, doc):
    rows = (
        db.query(LineAllocation.shopping_center_id, LineAllocation.method)
        .join(DocumentLine, LineAllocation.document_line_id == DocumentLine.id)
        .filter(DocumentLine.document_id == doc.id)
        .all()
    )
    return {(center, str(method)) for center, method in rows}


def test_category_decides_only_when_the_text_is_silent(db):
    centers, manager, _ = seed(db)
    silent = expense(db, 1, manager, "locazione lucerna", ("Canone marzo", "1000"))
    # The text says Centroluce, the category says Lirio: the invoice wins.
    written = expense(
        db, 2, manager, "locazioni centro lirio", ("Concessione spazio C.C. Centroluce", "2000")
    )
    db.flush()
    recompute(db, YEAR)
    assert centers_of(db, silent) == {(centers["Lucerna"].id, Method.CATEGORY.value)}
    assert centers_of(db, written) == {(centers["Centroluce"].id, Method.KEYWORD.value)}


def test_category_with_two_centers_waits_for_a_choice(db):
    centers, manager, _ = seed(db)
    doc = expense(db, 1, manager, "locazione valmora", ("Concessione spazio", "500"))
    # The same company, with the place written: it goes to its center whatever
    # the category.
    other = expense(db, 2, manager, "locazione valmora", ("Località: PRATELLO NUOVO", "700"))
    db.flush()
    recompute(db, YEAR)
    assert centers_of(db, doc) == set()
    assert centers_of(db, other) == {(centers["Centro Collina"].id, Method.KEYWORD.value)}

    db.add(
        CategoryRule(category="locazione valmora", shopping_center_id=centers["Gran Valmora"].id)
    )
    db.flush()
    recompute(db, YEAR)
    assert centers_of(db, doc) == {(centers["Gran Valmora"].id, Method.CATEGORY.value)}
    assert centers_of(db, other) == {(centers["Centro Collina"].id, Method.KEYWORD.value)}


def test_category_that_points_to_no_center(db):
    centers, _, mall = seed(db)
    centers["Lucerna"].supplier_id = mall.id
    doc = expense(db, 1, mall, "presidio lucerna", ("Servizio di presidio", "300"))
    db.add(CategoryRule(category="presidio lucerna", shopping_center_id=None))
    db.flush()
    recompute(db, YEAR)
    # The category is ignored; the supplier rule stays.
    assert centers_of(db, doc) == {(centers["Lucerna"].id, Method.COUNTERPARTY.value)}


def staff(client, db):
    _, secret = create_user(db, "amm@esempio.it", Role.AMMINISTRAZIONE)
    log_in(client, "amm@esempio.it", secret)


def test_categories_page_lists_suggests_and_saves(client, db):
    centers, manager, mall = seed(db)
    expense(db, 1, manager, "locazione valmora", ("Concessione spazio", "500"))
    expense(db, 2, manager, "LOCAZIONE VALMORA", ("Località: PRATELLO NUOVO", "700"))
    expense(db, 3, mall, "locazioni", ("Canone", "900"))
    expense(db, 4, mall, "locazione lucerna", ("Canone", "100"))
    db.commit()
    recompute(db, YEAR)
    db.commit()
    staff(client, db)

    found = {
        c["category"].lower(): c
        for c in client.get(f"/api/attribution/categories?year={YEAR}").json()
    }
    # Two ways to write the same category: a single entry.
    valmora = found["locazione valmora"]
    assert (valmora["documents"], valmora["amount"], valmora["decided"]) == (2, "1200.00", 0)
    assert valmora["choice"] == "auto"
    assert valmora["ambiguous"] == ["Gran Valmora", "Iperstore Valmora"]
    assert valmora["suppliers"] == [{"name": "Gestioni Spa", "centers": 1}]
    assert found["locazione lucerna"]["suggested"] == "Lucerna"
    assert found["locazione lucerna"]["decided"] == 1
    assert found["locazioni"]["suggested"] is None

    response = client.put(
        "/api/attribution/categories",
        json={
            "category": "Locazioni",
            "choice": "center",
            "shopping_center_id": centers["Marina Bloom"].id,
        },
    )
    assert response.status_code == 204
    found = {
        c["category"].lower(): c
        for c in client.get(f"/api/attribution/categories?year={YEAR}").json()
    }
    assert (found["locazioni"]["choice"], found["locazioni"]["decided"]) == ("center", 1)

    # Back to automatic: the rule goes away.
    client.put("/api/attribution/categories", json={"category": "locazioni", "choice": "auto"})
    assert db.query(CategoryRule).count() == 0
    missing = client.put(
        "/api/attribution/categories",
        json={"category": "locazioni", "choice": "center", "shopping_center_id": 999},
    )
    assert missing.status_code == 404


def test_operator_role_cannot_see_the_categories(client, db):
    _, secret = create_user(db, "op@esempio.it", Role.OPERATORE)
    log_in(client, "op@esempio.it", secret)
    assert client.get(f"/api/attribution/categories?year={YEAR}").status_code == 403


def test_always_overheads_supplier_beats_the_category(db):
    # The warehouse rented from a center's landlord: on FIC it has the center
    # category, but it is an overhead.
    centers, _, mall = seed(db)
    doc = expense(db, 1, mall, "locazione lucerna", ("LOCAZ. 01-07-25/30-09-25", "875"))
    db.flush()
    recompute(db, YEAR)
    assert centers_of(db, doc) == {(centers["Lucerna"].id, Method.CATEGORY.value)}

    db.add(CounterpartyRule(counterparty_id=mall.id, shopping_center_id=None))
    db.flush()
    recompute(db, YEAR)
    assert centers_of(db, doc) == set()
    assert is_overhead(doc, load_rules(db))


def test_rule_picked_from_the_page(client, db):
    centers, manager, mall = seed(db)
    doc = expense(db, 1, mall, "locazione lucerna", ("LOCAZ. 01-10-25/31-12-25", "875"))
    expense(db, 2, manager, None, ("Spazio Lucerna", "100"))
    expense(db, 3, manager, None, ("Spazio Centroluce", "100"))
    db.commit()
    recompute(db, YEAR)
    db.commit()
    staff(client, db)

    response = client.post(
        "/api/attribution/rules", json={"counterparty_id": mall.id, "shopping_center_id": None}
    )
    assert response.status_code == 204
    assert centers_of(db, doc) == set()
    rules = client.get("/api/attribution/rules").json()
    assert [(r["counterparty"], r["shopping_center"]) for r in rules] == [
        ("Mall Spa", "Spese generali")
    ]
    # Back on a center: the same rule changes.
    client.post(
        "/api/attribution/rules",
        json={"counterparty_id": mall.id, "shopping_center_id": centers["Centro Lirio"].id},
    )
    assert db.query(CounterpartyRule).count() == 1
    assert centers_of(db, doc) == {(centers["Lucerna"].id, Method.CATEGORY.value)}

    # Whoever works in several centers can only go to overheads.
    many = client.post(
        "/api/attribution/rules",
        json={"counterparty_id": manager.id, "shopping_center_id": centers["Lucerna"].id},
    )
    assert many.status_code == 409
    missing = client.post(
        "/api/attribution/rules", json={"counterparty_id": 999, "shopping_center_id": None}
    )
    assert missing.status_code == 404


def test_rule_for_a_single_year(client, db):
    # A landlord that in 2025 only invoiced the warehouse, Lucerna the other
    # years.
    centers, _, mall = seed(db)
    in_2025 = expense(db, 1, mall, "locazione lucerna", ("LOCAZ. 01-07-25/30-09-25", "875"))
    in_2026 = expense(db, 2, mall, "locazione lucerna", ("LOCAZ. 01-01-26/31-03-26", "875"))
    in_2026.document_date = date(2026, 1, 2)
    db.commit()
    staff(client, db)
    response = client.post(
        "/api/attribution/rules",
        json={"counterparty_id": mall.id, "shopping_center_id": None, "year": 2025},
    )
    assert response.status_code == 204
    recompute(db, 2026)
    db.commit()
    assert centers_of(db, in_2025) == set()
    assert centers_of(db, in_2026) == {(centers["Lucerna"].id, Method.CATEGORY.value)}
    rules = client.get("/api/attribution/rules").json()
    assert [(r["counterparty"], r["shopping_center"], r["year"]) for r in rules] == [
        ("Mall Spa", "Spese generali", 2025)
    ]
    # A general rule next to the yearly one: for 2025 the year wins.
    client.post(
        "/api/attribution/rules",
        json={"counterparty_id": mall.id, "shopping_center_id": centers["Centroluce"].id},
    )
    assert db.query(CounterpartyRule).count() == 2
    assert centers_of(db, in_2025) == set()
