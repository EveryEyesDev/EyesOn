"""Demo data to show the app (ADR-0013), removable with a single command.

demo-load creates:
- on an empty database, an invented business first (demo_world.py): six
  shopping centers, their landlords, twelve operators and almost two years of
  invoices, fixed costs included;
- two "(demo)" contract templates;
- eight contracts of invented operators, on the existing centers;
- one proforma per contract, almost all "issued" WITHOUT going through Fatture
  in Cloud (the number is "DEMO-n"): no call to FIC, no invoices; one in draft,
  one already overdue and unpaid.

demo-statement writes the CSV bank statement to upload on the Estratto conto
page: every row puts a reconciliation rule to the test.

demo-remove takes everything away: the movements of the demo CSV (recognised by
their fingerprint, like duplicates), manual matches on demo proformas,
proformas, demo contracts and templates, and the invented business. Other data
is not touched, and a real proforma matched by hand to a demo movement goes
back to "emesso".

Demo and real data can live together: automatic matching never links a demo
movement to a real proforma or a real movement to a demo proforma.
"""

from collections import Counter
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal
from functools import cache

from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from app import demo_world
from app.bank import fixed_costs as bank_costs
from app.bank import service as bank
from app.bank.models import BankImport, BankMovement
from app.bank.parser import parse
from app.bank.service import fingerprint
from app.contracts.models import (
    Contract,
    ContractKind,
    ContractPeriod,
    ContractStatus,
    ContractTemplate,
    Pricing,
    ShoppingCenter,
)
from app.proforma.models import Proforma, ProformaStatus
from app.proforma.service import generate
from app.signature.models import ContractSignature

# The mark on demo contracts: demo-remove looks for it.
MARK = "DEMO: dati di prova, si cancellano con il comando demo-remove."
TEMPLATE_SUFFIX = " (demo)"
VAT = Decimal("22")

ISSUE = date(2026, 11, 2)
DUE = date(2026, 11, 17)


class DemoError(Exception):
    """The demo cannot be loaded or removed: the message says why."""


@dataclass(frozen=True)
class DemoContract:
    operator: str
    net: Decimal
    kind: ContractKind = ContractKind.FISSO
    contract_status: ContractStatus = ContractStatus.FIRMATO
    proforma_status: ProformaStatus = ProformaStatus.EMESSO
    issue: date = ISSUE
    due: date = DUE
    # What it shows in the demo.
    note: str = ""


CONTRACTS = [
    DemoContract("Gelateria Aurora", Decimal("1000"), note="pagato per intero da un'altra persona"),
    DemoContract(
        "Profumi Boreale", Decimal("2000"), note="stesso importo di Cometa, nome in causale"
    ),
    DemoContract(
        "Cover Cometa", Decimal("2000"), note="stesso importo di Boreale: da abbinare a mano"
    ),
    DemoContract("Occhiali Delta", Decimal("2500"), note="acconto e saldo"),
    DemoContract("Borse Eclisse", Decimal("1250"), note="acconto senza nome: da abbinare a mano"),
    DemoContract(
        "Tisane Fenice",
        Decimal("750"),
        kind=ContractKind.SPOT,
        issue=date(2026, 11, 16),
        due=date(2026, 12, 1),
        note="pagato prima del proforma: non si abbina da solo",
    ),
    DemoContract(
        "Gioielli Iris",
        Decimal("1500"),
        due=date(2026, 11, 10),
        note="scaduto e non pagato",
    ),
    DemoContract(
        "Candele Luna",
        Decimal("600"),
        kind=ContractKind.MERCATINO,
        contract_status=ContractStatus.BOZZA,
        proforma_status=ProformaStatus.BOZZA,
        note="proforma in bozza: il suo pagamento non si abbina",
    ),
]

# The bank statement: date, Italian-style amount, payment reference. Order
# matters: rows are matched top to bottom like in the real file.
STATEMENT_ROWS = [
    ("03/11/2026", "1.220,00", "BONIFICO SEPA DA ROSSI MARIO CAUSALE SALDO NOVEMBRE"),
    ("04/11/2026", "2.440,00", "BONIFICO ISTANTANEO RIF 448812 NOVEMBRE"),
    ("05/11/2026", "2.440,00", "BONIFICO DA PROFUMI BOREALE SRL PROFORMA NOVEMBRE"),
    ("06/11/2026", "1.000,00", "BONIFICO OCCHIALI DELTA ACCONTO"),
    ("07/11/2026", "500,00", "BONIFICO ACCONTO SPAZIO NOVEMBRE"),
    ("10/11/2026", "915,00", "BONIFICO TISANE FENICE ANTICIPO"),
    ("11/11/2026", "3.355,00", "BONIFICO CUMULATIVO DUE PROFORMA"),
    ("12/11/2026", "2.050,00", "BONIFICO OCCHIALI DELTA SALDO"),
    ("13/11/2026", "732,00", "BONIFICO CANDELE LUNA"),
    ("14/11/2026", "-1.200,00", "PAGAMENTO CANONE CENTRO"),
    ("14/11/2026", "-2,50", "COMMISSIONI BONIFICO"),
]

TEMPLATES = {
    "Contratto spazio temporaneo"
    + TEMPLATE_SUFFIX: """CONTRATTO DI CONCESSIONE TEMPORANEA DI SPAZIO

Tra EyesOn S.r.l. e [Operatore].

EyesOn concede a [Operatore] l'uso della postazione [Postazione]
presso il centro commerciale [Centro commerciale] di [Città], dal [Data inizio]
al [Data fine].

Corrispettivi, IVA esclusa:
[Periodi]

Totale: [Totale].

Il pagamento avviene con bonifico entro la scadenza indicata nel proforma.

[Città], [Data di oggi]
""",
    "Contratto mercatino di Natale" + TEMPLATE_SUFFIX: """CONTRATTO PER IL MERCATINO DI NATALE

Tra EyesOn S.r.l. e [Operatore].

Casetta [Postazione] presso [Centro commerciale] ([Città]),
dal [Data inizio] al [Data fine].

Corrispettivo a corpo, IVA esclusa: [Totale].
[Periodi]

[Città], [Data di oggi]
""",
}


def is_demo_proforma(proforma: Proforma) -> bool:
    # Issued demo proformas have a "DEMO-n" number (never a FIC one).
    return (proforma.fic_number or "").startswith("DEMO-")


@cache
def statement_fingerprints() -> frozenset[str]:
    """Fingerprints of the demo bank statement movements: that is how they are
    recognised, like duplicates (bank.service.fingerprint).
    """
    seen: Counter[tuple] = Counter()
    marks = set()
    for movement in parse(statement_csv()):
        key = (movement.booking_date, movement.amount, movement.description)
        seen[key] += 1
        marks.add(fingerprint(movement, seen[key]))
    return frozenset(marks)


def statement_csv() -> bytes:
    """The demo bank statement, as the bank would export it."""
    lines = [
        "Intestatario;EYESON SRL (DEMO)",
        "Conto;DEMO - dati di prova",
        "",
        "Data contabile;Data valuta;Importo;Descrizione operazione",
    ]
    lines += [f"{day};{day};{amount};{text}" for day, amount, text in STATEMENT_ROWS]
    return ("\n".join(lines) + "\n").encode("utf-8-sig")


def is_loaded(db: Session) -> bool:
    return db.scalar(select(func.count(Contract.id)).where(Contract.notes == MARK)) > 0


def load(db: Session) -> list[Proforma]:
    if is_loaded(db):
        raise DemoError("La demo è già caricata: per rifarla, prima demo-remove")
    centers = db.scalars(
        select(ShoppingCenter).where(ShoppingCenter.is_active).order_by(ShoppingCenter.name)
    ).all()
    if not centers:
        # An empty database (a fresh clone): build the invented business first.
        demo_world.load(db)
        centers = db.scalars(
            select(ShoppingCenter).where(ShoppingCenter.is_active).order_by(ShoppingCenter.name)
        ).all()

    templates = []
    for name, body in TEMPLATES.items():
        template = db.scalar(select(ContractTemplate).where(ContractTemplate.name == name))
        template = template or ContractTemplate(name=name)
        template.body = body
        db.add(template)
        templates.append(template)
    db.flush()

    proformas = []
    for number, item in enumerate(CONTRACTS, start=1):
        weekly = (item.net / 4).quantize(Decimal("0.01"))
        contract = Contract(
            shopping_center_id=centers[(number - 1) % len(centers)].id,
            operator_name=item.operator,
            operator_email=f"demo{number}@esempio.it",
            kind=item.kind,
            status=item.contract_status,
            location=f"Postazione demo {number}",
            start_date=date(2026, 11, 1),
            end_date=date(2026, 11, 28),
            template_id=templates[1 if item.kind == ContractKind.MERCATINO else 0].id,
            notes=MARK,
            periods=[
                ContractPeriod(
                    position=0,
                    label="Novembre",
                    weeks=Decimal("4"),
                    pricing=Pricing.SETTIMANALE,
                    purchase_price=(weekly * Decimal("0.6")).quantize(Decimal("0.01")),
                    sale_price=weekly,
                )
            ],
        )
        db.add(contract)
        db.flush()
        (proforma,) = generate(db, contract, "unico", item.issue)
        # Fixed amounts, whatever the template VAT: they must match the demo
        # bank statement.
        proforma.amount_net = item.net
        proforma.vat_rate = VAT
        proforma.amount_gross = (item.net * (1 + VAT / 100)).quantize(Decimal("0.01"))
        proforma.due_date = item.due
        if item.proforma_status == ProformaStatus.EMESSO:
            # "Emesso" only here: no call to Fatture in Cloud.
            proforma.status = ProformaStatus.EMESSO
            proforma.fic_number = f"DEMO-{number}"
            proforma.issued_at = datetime.combine(item.issue, datetime.min.time(), tzinfo=UTC)
        proformas.append(proforma)
    db.flush()
    return proformas


@dataclass
class Removed:
    movements: int = 0
    unlinked: int = 0
    proformas: int = 0
    contracts: int = 0
    templates: int = 0
    documents: int = 0
    centers: int = 0


def remove(db: Session) -> Removed:
    removed = Removed()
    # The movements of the demo bank statement, from their fingerprint.
    marks = list(statement_fingerprints())
    # A demo movement matched by hand to a real proforma: unlink it like the
    # page does, so the real proforma goes back to "emesso" if it was paid.
    for movement in db.scalars(
        select(BankMovement).where(
            BankMovement.fingerprint.in_(marks), BankMovement.proforma_id.is_not(None)
        )
    ):
        if not is_demo_proforma(movement.proforma):
            bank.unlink(db, movement)
            removed.unlinked += 1
    # A one-off cost born from a demo movement goes away with it.
    for movement in db.scalars(
        select(BankMovement).where(
            BankMovement.fingerprint.in_(marks), BankMovement.fixed_cost_id.is_not(None)
        )
    ):
        bank_costs.unlink(db, movement)
    imports = set(
        db.scalars(select(BankMovement.import_id).where(BankMovement.fingerprint.in_(marks)))
    )
    removed.movements = db.execute(
        delete(BankMovement).where(BankMovement.fingerprint.in_(marks))
    ).rowcount
    for import_id in imports:
        left = db.scalar(
            select(func.count(BankMovement.id)).where(BankMovement.import_id == import_id)
        )
        if not left:
            db.execute(delete(BankImport).where(BankImport.id == import_id))

    contract_ids = list(db.scalars(select(Contract.id).where(Contract.notes == MARK)))
    proforma_ids = list(
        db.scalars(select(Proforma.id).where(Proforma.contract_id.in_(contract_ids)))
    )
    # A real movement matched by hand to a demo proforma goes back to
    # unmatched.
    removed.unlinked += db.execute(
        update(BankMovement)
        .where(BankMovement.proforma_id.in_(proforma_ids))
        .values(proforma_id=None, match_method=None)
    ).rowcount
    removed.proformas = db.execute(delete(Proforma).where(Proforma.id.in_(proforma_ids))).rowcount
    db.execute(delete(ContractSignature).where(ContractSignature.contract_id.in_(contract_ids)))
    for contract in db.scalars(select(Contract).where(Contract.id.in_(contract_ids))):
        db.delete(contract)
        removed.contracts += 1
    db.flush()
    removed.templates = db.execute(
        delete(ContractTemplate).where(ContractTemplate.name.in_(list(TEMPLATES)))
    ).rowcount
    world = demo_world.remove(db)
    removed.documents, removed.centers = world.documents, world.centers
    db.flush()
    return removed
