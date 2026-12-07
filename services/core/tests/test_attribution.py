from datetime import date
from decimal import Decimal

from sqlalchemy import event

from app.attribution.engine import Rules, allocate, match_centers, split
from app.attribution.lines import LineKind
from app.attribution.models import Method
from app.auth.models import Role
from app.contracts.models import ShoppingCenter
from app.fic.models import Counterparty, Direction, Document, DocumentLine
from tests.helpers import create_user, log_in

KEYWORDS = [(1, "valmora"), (2, "gran valmora"), (3, "vela"), (4, "ametista"), (5, "lucerna")]


# --- Keywords
# --------------------------------------------------------------------


def test_short_keyword_only_matches_whole_words():
    assert match_centers("NIMBO presso Vela", KEYWORDS) == {3}
    assert match_centers("Velette da barba", KEYWORDS) == set()


def test_longest_keyword_wins():
    # "gran valmora" must not also trigger "valmora" (another center).
    assert match_centers("Postazione Gran Valmora", KEYWORDS) == {2}
    assert match_centers("Postazione Valmora", KEYWORDS) == {1}


def test_long_keyword_must_start_at_word_start():
    keywords = [(6, "porto"), (7, "piazza porto"), (5, "lucerna")]
    # "trasporto" and "supporto" are not Piazza porto.
    assert match_centers("Trasporto merci, supporto tecnico", keywords) == set()
    assert match_centers("Postazione Porto", keywords) == {6}
    assert match_centers("Spot Piazza porto", keywords) == {7}
    # Glued after is still fine, glued before only after "CC".
    assert match_centers("CC Lucerna2024", keywords) == {5}
    assert match_centers("Contratto CCLucerna,CORT_3", keywords) == {5}
    assert match_centers("Alucerna", keywords) == set()


def test_line_naming_several_centers():
    assert match_centers("Spot Lucerna, Ametista", KEYWORDS) == {4, 5}


def test_equal_split_without_losing_cents():
    parts = split(Decimal("100.00"), 3)
    assert parts == [Decimal("33.33"), Decimal("33.33"), Decimal("33.34")]
    assert sum(parts) == Decimal("100.00")


def test_cents_go_to_the_same_center_in_every_database():
    # The same document in two databases where the centers have swapped ids
    # (local and server): the leftover cent always goes to the last center in
    # alphabetical order, not to the highest id.
    doc = document(("Spot Lucerna, Ametista", "100.01"), ("Bollo", "0.01"))
    for lucerna, ametista in ((4, 5), (5, 4)):
        rules_ = Rules(
            keywords=[(lucerna, "lucerna"), (ametista, "ametista")],
            counterparty={},
            manual={},
            center_names={lucerna: "Lucerna", ametista: "Ametista"},
        )
        per_center: dict[str, Decimal] = {}
        for _line, center, amount, _method in allocate(doc, rules_):
            name = rules_.center_names[center]
            per_center[name] = per_center.get(name, Decimal(0)) + amount
        assert per_center == {"Lucerna": Decimal("50.02"), "Ametista": Decimal("50.00")}


# --- Splitting a document
# --------------------------------------------------------


def document(*lines: tuple[str, str], counterparty_id=None, doc_id=1) -> Document:
    doc = Document(id=doc_id, counterparty_id=counterparty_id)
    doc.lines = [
        DocumentLine(id=i, description=text, net_amount=Decimal(amount), quantity=1, position=i)
        for i, (text, amount) in enumerate(lines, start=1)
    ]
    return doc


def rules(counterparty=None, manual=None) -> Rules:
    return Rules(keywords=KEYWORDS, counterparty=counterparty or {}, manual=manual or {})


def test_lines_without_center_follow_the_other_lines():
    doc = document(("Canone Lucerna", "300"), ("Canone Ametista", "100"), ("Bollo", "40"))
    quotas = {
        (line.id, center): (amount, method)
        for line, center, amount, method in allocate(doc, rules())
    }
    # The "Bollo" line is split 3 to 1, like the recognised lines.
    assert quotas[(3, 5)] == (Decimal("30.00"), Method.DOCUMENT)
    assert quotas[(3, 4)] == (Decimal("10.00"), Method.DOCUMENT)
    assert quotas[(1, 5)] == (Decimal("300"), Method.KEYWORD)


def test_counterparty_rule_when_no_line_names_a_center():
    doc = document(("Canone mensile", "500"), counterparty_id=9)
    quotas = allocate(doc, rules(counterparty={9: 4}))
    assert [(c, a, m) for _, c, a, m in quotas] == [(4, Decimal("500"), Method.COUNTERPARTY)]


def test_manual_choice_beats_keywords():
    doc = document(("Canone Lucerna", "500"))
    quotas = allocate(doc, rules(manual={1: 4}))
    assert [(c, m) for _, c, _, m in quotas] == [(4, Method.MANUAL)]


def test_document_without_clues_stays_unassigned():
    assert allocate(document(("Consulenza", "100")), rules()) == []


# --- API: dashboard and queue
# ----------------------------------------------------


def seed(db):
    """Two centers, one operator working in both, one supplier per center."""
    lucerna = ShoppingCenter(name="Lucerna", keywords="lucerna")
    ametista = ShoppingCenter(name="Ametista", keywords="ametista")
    operator = Counterparty(name="Operatore Uno", is_supplier=False)
    landlord = Counterparty(name="Proprietà Lucerna", is_supplier=True)
    unknown = Counterparty(name="Fornitore misterioso", is_supplier=True)
    db.add_all([lucerna, ametista, operator, landlord, unknown])
    db.flush()

    def add(fic_id, direction, party, *lines):
        doc = Document(
            fic_id=fic_id,
            direction=direction,
            doc_type="invoice" if direction == Direction.ISSUED else "expense",
            document_date=date(2026, 3, 1),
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

    add(
        1,
        Direction.ISSUED,
        operator,
        ("Postazione Lucerna", "3000"),
        ("Postazione Ametista", "1000"),
    )
    add(2, Direction.RECEIVED, landlord, ("Canone spazio Lucerna", "1200"))
    mystery = add(3, Direction.RECEIVED, unknown, ("Servizi vari", "800"))
    db.commit()
    return lucerna, ametista, mystery


def staff_login(client, db):
    _, secret = create_user(db, "amm@esempio.it", Role.AMMINISTRAZIONE)
    log_in(client, "amm@esempio.it", secret)


def test_dashboard_revenue_paid_and_margins(client, db):
    staff_login(client, db)
    seed(db)
    assert client.post("/api/attribution/recompute", json={"year": 2026}).json() == {
        "unassigned": 1
    }

    data = client.get("/api/dashboard", params={"year": 2026}).json()
    centers = {c["name"]: c for c in data["centers"]}
    assert Decimal(centers["Lucerna"]["revenue"]) == Decimal("3000")
    assert Decimal(centers["Lucerna"]["cost"]) == Decimal("1200")
    assert Decimal(centers["Lucerna"]["margin"]) == Decimal("1800")
    assert Decimal(centers["Ametista"]["margin"]) == Decimal("1000")
    # The operator brings all of Lucerna's revenue: they take all of its cost.
    operator = data["operators"][0]
    assert Decimal(operator["cost_share"]) == Decimal("1200.00")
    assert Decimal(operator["margin"]) == Decimal("2800.00")
    # The 800 of the mystery supplier are not attributed to any center.
    assert Decimal(data["kpi"]["unattributed_cost"]) == Decimal("800")
    assert Decimal(data["months"][2]["revenue"]) == Decimal("4000")


def test_manual_assignment_is_remembered_for_the_counterparty(client, db):
    staff_login(client, db)
    _, ametista, mystery = seed(db)
    client.post("/api/attribution/recompute", json={"year": 2026})
    queue = client.get("/api/attribution/unassigned", params={"year": 2026}).json()
    assert [d["id"] for d in queue] == [mystery.id]

    response = client.post(
        "/api/attribution/assign",
        json={"document_id": mystery.id, "shopping_center_id": ametista.id, "remember": True},
    )
    assert response.status_code == 204
    assert client.get("/api/attribution/unassigned", params={"year": 2026}).json() == []
    rules_list = client.get("/api/attribution/rules").json()
    assert rules_list[0]["counterparty"] == "Fornitore misterioso"

    # Deleting the rule puts the document back in the queue.
    client.delete(f"/api/attribution/rules/{rules_list[0]['id']}")
    assert len(client.get("/api/attribution/unassigned", params={"year": 2026}).json()) == 1


def test_operator_role_cannot_see_the_dashboard(client, db):
    _, secret = create_user(db, "op@esempio.it", Role.OPERATORE)
    log_in(client, "op@esempio.it", secret)
    assert client.get("/api/dashboard", params={"year": 2026}).status_code == 403


# --- Year-end projection
# ---------------------------------------------------------


def test_share_of_a_contract_falling_in_a_period():
    from app.contracts.calc import share_between, year_share
    from app.contracts.models import Contract

    # Market from 14/11/2025 to 11/01/2026: 59 days, 48 of them in 2025.
    market = Contract(start_date=date(2025, 11, 14), end_date=date(2026, 1, 11))
    assert year_share(market, 2025) == Decimal(48) / Decimal(59)
    assert year_share(market, 2026) == Decimal(11) / Decimal(59)
    # The two parts make up the whole contract: nothing counted twice.
    assert year_share(market, 2025) + year_share(market, 2026) == 1
    assert year_share(market, 2024) == 0
    assert share_between(market, date(2025, 12, 1), date(2025, 12, 31)) == Decimal(31) / Decimal(59)


# --- Rules added with sectors
# ----------------------------------------------------


def test_operator_in_several_centers_gets_no_automatic_rule():
    # The same operator has a document at Lucerna and one without a center:
    # the "always Ametista" rule must not fire.
    doc = document(("Canone mensile", "500"), counterparty_id=9)
    quotas = allocate(doc, Rules(KEYWORDS, {9: 4}, {}, multi_center={9}))
    assert quotas == []


def test_reversal_follows_the_referenced_invoice():
    cited = document(("Locazione Lucerna", "900"), counterparty_id=9, doc_id=2)
    storno = document(("STORNO TOTALE della fattura n 246 del 8/10/2025", "-900"), doc_id=3)
    storno.document_date = date(2025, 10, 9)
    found = {}

    def find(doc, number, year):
        found["args"] = (number, year)
        return cited

    quotas = allocate(storno, Rules(KEYWORDS, {}, {}, find_document=find))
    assert found["args"] == ("246", 2025)
    assert [(c, a, m) for _, c, a, m in quotas] == [(5, Decimal("-900"), Method.REFERENCE)]


def test_center_written_only_in_the_heading():
    doc = document(("ESPOSIZIONE TEMPORANEA", "2200"))
    doc.description = "EMISSIONE FATTURE Gallerie Ametista"
    quotas = allocate(doc, rules())
    assert [(c, m) for _, c, _, m in quotas] == [(4, Method.KEYWORD)]


def classified(text: str, counterparty_id=None, operator_sector=None) -> DocumentLine:
    from app.attribution.engine import classify

    doc = document((text, "100"), counterparty_id=counterparty_id)
    doc.direction = Direction.ISSUED
    doc.document_date = date(2025, 12, 2)
    sectors = [(1, "velluto"), (2, "ambra"), (3, "nimbo"), (4, "guscio lab")]
    rules_ = Rules(KEYWORDS, {}, {}, sectors=sectors, operator_sector=operator_sector or {})
    classify(doc.lines[0], doc, rules_)
    return doc.lines[0]


def test_sector_from_the_brand_in_the_line():
    line = classified("Locazione espositiva VELLUTO presso Lucerna dal 01/12/2025 al 28/12/2025")
    assert (line.sector_id, line.brand) == (1, "velluto")
    assert line.kind == LineKind.CANONE
    assert (line.period_start, line.period_end) == (date(2025, 12, 1), date(2025, 12, 28))
    assert line.christmas


def test_operator_sector_when_the_line_names_no_brand():
    line = classified("Locazione presso Ametista", counterparty_id=7, operator_sector={7: 2})
    assert (line.sector_id, line.brand) == (2, None)
    # The brand in the line beats the choice made for the operator.
    line = classified("Locazione Nimbo presso Ametista", counterparty_id=7, operator_sector={7: 2})
    assert line.sector_id == 3


def test_two_sectors_in_the_same_line_need_review():
    line = classified("Locazione Nimbo e Guscio lab presso Lucerna", counterparty_id=7)
    assert line.sector_id is None


def test_refund_next_to_rent_follows_its_invoice():
    cited = document(("Acconto postazione Ametista", "1200"), counterparty_id=9, doc_id=2)
    doc = document(
        ("Locazione Lucerna dal 25/12/2025 al 11/01/2026", "1500"),
        ("RESTITUZIONE ACCONTO rif fattura 244 del 08/10/2025", "-1200"),
        doc_id=3,
    )
    doc.document_date = date(2025, 12, 23)
    quotas = allocate(doc, Rules(KEYWORDS, {}, {}, find_document=lambda *_: cited))
    assert [(line.id, c, a, m) for line, c, a, m in quotas] == [
        (1, 5, Decimal("1500"), Method.KEYWORD),
        (2, 4, Decimal("-1200"), Method.REFERENCE),
    ]


def test_dashboard_reads_the_rules_only_once(client, db):
    # Period and comparison use the same rules: with a remote database every
    # extra read is noticeable.
    staff_login(client, db)
    seed(db)
    seen: list[str] = []

    def record(conn, cursor, statement, *args):
        if "FROM category_rules" in statement:
            seen.append(statement)

    engine = db.get_bind().engine
    event.listen(engine, "before_cursor_execute", record)
    try:
        response = client.get(
            "/api/dashboard", params={"start": "2026-01-01", "end": "2026-12-31", "compare": "anno"}
        )
    finally:
        event.remove(engine, "before_cursor_execute", record)
    assert response.status_code == 200
    assert len(seen) <= 1
