"""A small invented business for the demo: shopping centers, suppliers,
operators and two years of invoices, as if they had been imported from
Fatture in Cloud.

Everything here is fictional and deterministic (fixed seed, fixed dates), so
the demo looks the same on every machine and the tests can rely on it.

Demo rows are recognisable without an extra column:
- documents and counterparties have a negative FIC id (real ones are positive);
- centers are the ones whose supplier is a demo counterparty;
- sectors and cost categories are matched by name, fixed costs by their note;
- the FIC syncs that "imported" the demo years carry a fixed timestamp. The
  year before the first one is "imported" too, with no documents: the business
  did not exist yet, and the projections compare with two years back.
"""

import random
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.attribution import engine
from app.attribution.models import CounterpartySector, Sector
from app.contracts.models import Contract, ShoppingCenter
from app.costs.models import CostCategory, CostKind, FixedCost, Frequency
from app.fic.models import Counterparty, Direction, Document, DocumentLine, SyncRun

FIRST_YEAR = 2025
# The last month with invoices: the demo contracts and bank statement are in
# November 2026, so the history stops right before them.
LAST_MONTH = date(2026, 10, 1)
VAT = Decimal("22")
CENT = Decimal("0.01")
NOTE = "DEMO"
# When the demo years were "imported": without a successful sync per year the
# dashboard would warn that the years were never imported from FIC.
SYNCED_AT = datetime(2026, 11, 1, 6, 0, tzinfo=UTC)

MONTHS = [
    "gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno",
    "luglio", "agosto", "settembre", "ottobre", "novembre", "dicembre",
]  # fmt: skip


@dataclass(frozen=True)
class DemoCenter:
    name: str
    city: str
    keyword: str
    supplier: str


@dataclass(frozen=True)
class DemoOperator:
    name: str
    sector: str
    centers: tuple[int, ...]
    weekly: int  # weekly rent charged to the operator, in euro


CENTERS = [
    DemoCenter("Galleria Quarzo", "Milano", "quarzo", "Quarzo Gestioni S.r.l."),
    DemoCenter("Parco Lumen", "Torino", "lumen", "Lumen Retail S.p.A."),
    DemoCenter("Corte Ametista", "Bologna", "ametista", "Ametista Immobiliare S.r.l."),
    DemoCenter("Piazza Orione", "Verona", "orione", "Orione Property S.r.l."),
    DemoCenter("Borgo Zefiro", "Firenze", "zefiro", "Zefiro Centri S.r.l."),
    DemoCenter("Vetrina Nord", "Bergamo", "vetrina nord", "Nord Spazi S.r.l."),
]

SECTORS = {
    "Alimentari": "gelateria|caffè|tisane",
    "Bellezza": "profumi|saponi",
    "Accessori": "cover|occhiali|borse|gioielli|calze",
    "Casa e regalo": "candele|giochi",
}

OPERATORS = [
    DemoOperator("Gelateria Aurora", "Alimentari", (0, 2), 260),
    DemoOperator("Profumi Boreale", "Bellezza", (1,), 420),
    DemoOperator("Cover Cometa", "Accessori", (0, 3, 5), 310),
    DemoOperator("Occhiali Delta", "Accessori", (2,), 380),
    DemoOperator("Borse Eclisse", "Accessori", (4,), 290),
    DemoOperator("Tisane Fenice", "Alimentari", (3,), 180),
    DemoOperator("Gioielli Iris", "Accessori", (1, 4), 450),
    DemoOperator("Candele Luna", "Casa e regalo", (5,), 150),
    DemoOperator("Caffè Nettuno", "Alimentari", (0,), 340),
    DemoOperator("Giochi Orsa", "Casa e regalo", (2, 5), 220),
    DemoOperator("Calze Pegaso", "Accessori", (3,), 160),
    DemoOperator("Saponi Rigel", "Bellezza", (4, 1), 200),
]

# Office costs that belong to no center: they lower the company margin only.
FIXED_COSTS = [
    ("Stipendi", "Personale", Decimal("2600"), Frequency.MENSILE),
    ("Affitto ufficio", "Sede", Decimal("650"), Frequency.MENSILE),
    ("Commercialista", "Consulenze", Decimal("900"), Frequency.TRIMESTRALE),
    ("Software e abbonamenti", "Sede", Decimal("120"), Frequency.MENSILE),
]


def months() -> list[date]:
    result, day = [], date(FIRST_YEAR, 1, 1)
    while day <= LAST_MONTH:
        result.append(day)
        day = date(day.year + day.month // 12, day.month % 12 + 1, 1)
    return result


def is_loaded(db: Session) -> bool:
    return bool(db.scalar(select(func.count(Document.id)).where(Document.fic_id < 0)))


def load(db: Session) -> None:
    # Not for security: a fixed seed so the demo is the same everywhere.
    rng = random.Random(2026)  # noqa: S311
    ids = iter(range(-1, -1_000_000, -1))

    sectors = {name: Sector(name=name, keywords=words) for name, words in SECTORS.items()}
    db.add_all(sectors.values())
    suppliers = [Counterparty(fic_id=next(ids), is_supplier=True, name=c.supplier) for c in CENTERS]
    db.add_all(suppliers)
    db.flush()
    centers = [
        ShoppingCenter(name=c.name, city=c.city, keywords=c.keyword, supplier_id=s.id)
        for c, s in zip(CENTERS, suppliers, strict=True)
    ]
    db.add_all(centers)
    operators = []
    for number, item in enumerate(OPERATORS, start=1):
        party = Counterparty(
            fic_id=next(ids),
            name=f"{item.name} S.r.l.",
            vat_number=f"IT0{number:010d}",
            email=f"amministrazione{number}@example.com",
        )
        operators.append(party)
    db.add_all(operators)
    db.flush()
    db.add_all(
        CounterpartySector(counterparty_id=party.id, sector_id=sectors[item.sector].id)
        for party, item in zip(operators, OPERATORS, strict=True)
    )

    today = date(2026, 11, 1)
    for month in months():
        label = f"{MONTHS[month.month - 1]} {month.year}"
        christmas = month.month in (11, 12)
        bought: dict[int, Decimal] = {}
        for party, item in zip(operators, OPERATORS, strict=True):
            # Some operators skip a few months, like real temporary spaces.
            if rng.random() < 0.12:
                continue
            lines = []
            for index in item.centers:
                weekly = Decimal(item.weekly) * Decimal(rng.uniform(0.9, 1.15))
                if christmas:
                    weekly *= Decimal("1.6")
                net = (weekly * Decimal("4.3")).quantize(CENT)
                lines.append(f"Locazione spazio espositivo {CENTERS[index].name} - {label}|{net}")
                # The center charges roughly 60% of what the operator pays.
                bought[index] = bought.get(index, Decimal(0)) + (net * Decimal("0.6"))
            if rng.random() < 0.15:
                lines.append(f"Spese da noi sostenute imposta di registro|{Decimal('67.00')}")
            _document(db, next(ids), Direction.ISSUED, party, month, lines, today, rng)
        for index, amount in bought.items():
            name, total = CENTERS[index].name, amount.quantize(CENT)
            line = f"Canone postazioni temporanee {name} {label}|{total}"
            _document(
                db, next(ids), Direction.RECEIVED, suppliers[index], month, [line], today, rng
            )

    categories = {}
    for description, category, amount, frequency in FIXED_COSTS:
        if category not in categories:
            categories[category] = db.scalar(
                select(CostCategory).where(CostCategory.name == category)
            ) or CostCategory(name=category)
            db.add(categories[category])
        db.add(
            FixedCost(
                description=description,
                category=categories[category],
                amount=amount,
                kind=CostKind.RICORRENTE,
                frequency=frequency,
                start_date=date(FIRST_YEAR, 1, 1),
                notes=NOTE,
            )
        )
    db.flush()
    for year in range(FIRST_YEAR - 1, LAST_MONTH.year + 1):
        count = db.scalar(
            select(func.count(Document.id)).where(
                Document.fic_id < 0, func.extract("year", Document.document_date) == year
            )
        )
        db.add(
            SyncRun(
                year=year,
                started_at=SYNCED_AT,
                finished_at=SYNCED_AT,
                status="ok",
                documents=count or 0,
            )
        )
        engine.recompute(db, year)


def _document(
    db: Session,
    fic_id: int,
    direction: Direction,
    party: Counterparty,
    month: date,
    lines: list[str],
    today: date,
    rng: random.Random,
) -> None:
    items = []
    for position, text in enumerate(lines):
        description, amount = text.split("|")
        items.append(
            DocumentLine(
                position=position,
                description=description,
                quantity=Decimal(1),
                net_amount=Decimal(amount),
                vat_rate=VAT,
            )
        )
    net = sum((line.net_amount for line in items), Decimal(0))
    vat = (net * VAT / 100).quantize(CENT)
    issued = date(month.year, month.month, 5 if direction == Direction.ISSUED else 10)
    due = date(month.year + month.month // 12, month.month % 12 + 1, 1)
    # Older invoices are paid; the last two months leave something to chase.
    recent = (today.year - due.year) * 12 + today.month - due.month < 2
    paid = Decimal(0) if recent and rng.random() < 0.5 else net + vat
    prefix = "FV" if direction == Direction.ISSUED else "FA"
    db.add(
        Document(
            fic_id=fic_id,
            direction=direction,
            doc_type="invoice",
            number=f"{prefix}-{month.year}-{-fic_id:04d}",
            document_date=issued,
            counterparty=party,
            amount_net=net,
            amount_vat=vat,
            amount_gross=net + vat,
            due_date=due,
            fic_paid=paid,
            lines=items,
        )
    )


@dataclass
class RemovedWorld:
    documents: int = 0
    centers: int = 0


def remove(db: Session) -> RemovedWorld:
    removed = RemovedWorld()
    demo_parties = select(Counterparty.id).where(Counterparty.fic_id < 0)
    removed.documents = db.execute(delete(Document).where(Document.fic_id < 0)).rowcount
    # A center that someone used for a real contract stays.
    used = select(Contract.shopping_center_id)
    removed.centers = db.execute(
        delete(ShoppingCenter).where(
            ShoppingCenter.supplier_id.in_(demo_parties), ShoppingCenter.id.not_in(used)
        )
    ).rowcount
    db.execute(delete(Counterparty).where(Counterparty.fic_id < 0))
    for name, words in SECTORS.items():
        db.execute(delete(Sector).where(Sector.name == name, Sector.keywords == words))
    db.execute(delete(FixedCost).where(FixedCost.notes == NOTE))
    db.execute(delete(SyncRun).where(SyncRun.started_at == SYNCED_AT))
    for name in {category for _, category, _, _ in FIXED_COSTS}:
        category = db.scalar(select(CostCategory).where(CostCategory.name == name))
        if category is not None and not db.scalar(
            select(func.count(FixedCost.id)).where(FixedCost.category_id == category.id)
        ):
            db.delete(category)
    db.flush()
    return removed
