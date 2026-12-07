"""Receivables and payables, and matching bank movements to them (ADR-0009).

**Receivables**: issued invoices and proformas not fully paid yet. A proforma
that already became an invoice is gone: only the invoice remains (FIC links it
to the proforma with "original_document"), so the same money is not counted
twice. **Payables**: received invoices not paid yet.

What is already paid comes from two sources looking at the same money: the
installments marked as paid on FIC and the bank movements matched here. We take
the larger of the two, never the sum.

**Automatic matching, never a guess.** A movement is matched on its own only
when there is exactly one candidate:

1. the payment reference quotes the document number ("fattura 210", "PF 12"):
   it is that one if a single open document has that number (on a tie, the
   operator name counts, then the center), otherwise nothing, not even with the
   rules below: a written number beats the amount;
2. the amount equals what is left of a single document; if there are more, keep
   the one of the operator named in the reference, then the one of the named
   center; if still in doubt, nothing;
3. the amount is smaller (deposit, installment): only if the reference names
   the operator and they have a single open document that can contain it (here
   too the named center can break a tie);
4. amount larger than everything: never on its own.

This way an operator with two open invoices in two centers who pays without
saying which never ends up on the wrong center: the movement stays to be
matched, with the candidates in order.
"""

import re
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from typing import Literal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.attribution.engine import load_rules, match_centers
from app.attribution.models import LineAllocation
from app.bank.models import BankMovement
from app.contracts.models import ShoppingCenter
from app.fic.models import Direction, Document, DocumentLine, FicProforma
from app.proforma.models import Proforma, ProformaStatus
from app.proforma.service import ProformaError

ZERO = Decimal("0")
Side = Literal["in", "out"]

# A document number quoted in the payment reference: "fattura 210", "FT. N.
# 12", "fatt. nr 63/2025", "PF 12", "proforma n° 7". The word in front is
# required: a bare number ("RIF 99812") could be anything.
CITED_NUMBER = re.compile(
    r"\b(?:fattur\w*|fatt|ft|pf|proforma|pro\s?forma)\b\.?\s*"
    r"(?:n\.?|nr\.?|num\.?|n°|numero)?\s*(\d{1,6})\b",
    re.IGNORECASE,
)
# Company name words that identify nobody: "Centro Commerciale Esempio Spa" is
# not named by "PAGAMENTO CANONE CENTRO".
GENERIC = {
    "srl", "srls", "spa", "snc", "sas", "the", "and", "societa", "società", "italia",
    "italy", "centro", "centri", "commerciale", "commerciali", "gestione", "gestioni",
    "immobiliare", "immobiliari", "management", "servizi", "service", "services",
    "group", "gruppo", "holding", "real", "estate", "shopping", "center", "centre",
    "mall", "galleria", "gallerie", "consorzio", "operatori", "cooperativa",
}  # fmt: skip
# How long before the first uploaded movement documents are considered:
# invoices from the two months before are often paid in the first movements.
BEFORE_COVERAGE_DAYS = 60


@dataclass
class Item:
    """A document with something to collect or to pay."""

    key: str  # "fattura:12", "spesa:40", "proforma-fic:3", "proforma:5"
    kind: Literal["fattura", "spesa", "proforma"]
    side: Side
    counterparty_id: int | None
    counterparty: str
    number: str | None
    date: date
    due_date: date | None
    total: Decimal
    paid: Decimal
    centers: dict[int, str] = field(default_factory=dict)
    # The app proforma behind this item, if any: matching goes through it, so
    # its status changes too (paid).
    proforma: Proforma | None = None
    demo: bool = False
    # Other numbers the operator may quote it with: an invoice born from a
    # proforma is often paid quoting the proforma number.
    aliases: list[str] = field(default_factory=list)

    @property
    def left(self) -> Decimal:
        return self.total - self.paid

    @property
    def digits(self) -> set[str]:
        """The numbers inside the document number: "12/A" -> 12, "FT-9" -> 9,
        "123/2025" -> 123 (the year alone does not identify an invoice).
        """
        found: set[str] = set()
        for number in [self.number or "", *self.aliases]:
            groups = [g.lstrip("0") or "0" for g in re.findall(r"\d+", number)]
            useful = [g for g in groups if not re.fullmatch(r"20\d\d", g)]
            found |= set(useful or groups)
        return found


def coverage_start(db: Session) -> date | None:
    """From when documents are considered: two months before the first uploaded
    movement. Before that we do not know what was paid through the bank (on FIC
    many expenses stay "unpaid" forever), so older documents are left out of
    the lists and are not matched.
    """
    first = db.scalar(select(func.min(BankMovement.booking_date)))
    return first - timedelta(days=BEFORE_COVERAGE_DAYS) if first else None


def open_items(db: Session, side: Side, since: date | None = None) -> list[Item]:
    """Items still to collect (side="in") or to pay ("out"), oldest due date first."""
    items = _incoming(db) if side == "in" else _outgoing(db)
    if since is not None:
        items = [i for i in items if i.date >= since]
    items = [i for i in items if i.left > 0]
    items.sort(key=lambda i: (i.due_date or i.date, i.date, i.key))
    return items


def _bank_totals(db: Session, column) -> dict[int, Decimal]:  # noqa: ANN001
    rows = db.execute(
        select(column, func.sum(BankMovement.amount)).where(column.is_not(None)).group_by(column)
    ).all()
    return {key: total for key, total in rows}


def _incoming(db: Session) -> list[Item]:
    from app import demo  # here and not at the top: demo uses the bank service

    on_document = _bank_totals(db, BankMovement.document_id)
    on_fic_proforma = _bank_totals(db, BankMovement.fic_proforma_id)
    on_proforma = _bank_totals(db, BankMovement.proforma_id)
    proformas = db.scalars(select(Proforma).where(Proforma.status != ProformaStatus.BOZZA)).all()
    by_fic_id = {p.fic_id: p for p in proformas if p.fic_id}
    fic_proformas = db.scalars(select(FicProforma)).all()
    fic_by_fic_id = {p.fic_id: p for p in fic_proformas}

    invoices = db.scalars(
        select(Document).where(
            Document.direction == Direction.ISSUED,
            Document.doc_type == "invoice",
            Document.amount_gross > 0,
        )
    ).all()
    converted = {d.original_proforma_fic_id for d in invoices if d.original_proforma_fic_id}
    centers = _document_centers(db, [d.id for d in invoices])

    def proforma_numbers(fic_id: int | None) -> list[str]:
        numbers = []
        if fic_id in fic_by_fic_id:
            numbers.append(fic_by_fic_id[fic_id].number or "")
        if fic_id in by_fic_id:
            numbers.append(by_fic_id[fic_id].fic_number or "")
        return [n for n in numbers if n]

    def proforma_payments(fic_id: int | None) -> Decimal:
        """Payments already matched to the proforma an item comes from."""
        if fic_id is None:
            return ZERO
        total = ZERO
        if fic_id in fic_by_fic_id:
            total += on_fic_proforma.get(fic_by_fic_id[fic_id].id, ZERO)
        if fic_id in by_fic_id:
            total += on_proforma.get(by_fic_id[fic_id].id, ZERO)
        return total

    items: list[Item] = []
    for doc in invoices:
        bank = on_document.get(doc.id, ZERO) + proforma_payments(doc.original_proforma_fic_id)
        items.append(
            Item(
                key=f"fattura:{doc.id}",
                kind="fattura",
                side="in",
                counterparty_id=doc.counterparty_id,
                counterparty=doc.counterparty.name if doc.counterparty else "—",
                number=doc.number,
                date=doc.document_date,
                due_date=doc.due_date,
                total=doc.amount_gross,
                paid=max(doc.fic_paid, bank),
                centers=centers.get(doc.id, {}),
                aliases=proforma_numbers(doc.original_proforma_fic_id),
            )
        )

    rules = load_rules(db)
    names = dict(db.execute(select(ShoppingCenter.id, ShoppingCenter.name)).all())
    for fic in fic_proformas:
        if fic.fic_id in converted:
            continue
        mine = by_fic_id.get(fic.fic_id)
        if mine is not None and mine.status in (ProformaStatus.ANNULLATO, ProformaStatus.FATTURATO):
            continue
        found = match_centers((fic.description or "").lower(), rules.keywords)
        if mine is not None:
            found.add(mine.contract.shopping_center_id)
        items.append(
            Item(
                key=f"proforma-fic:{fic.id}",
                kind="proforma",
                side="in",
                counterparty_id=fic.counterparty_id,
                counterparty=fic.counterparty.name if fic.counterparty else "—",
                number=fic.number,
                date=fic.document_date,
                due_date=fic.due_date,
                total=fic.amount_gross,
                paid=max(fic.fic_paid, proforma_payments(fic.fic_id)),
                centers={c: names.get(c, "?") for c in found},
                proforma=mine,
            )
        )

    # App proformas issued but not yet read back from FIC (or demo ones).
    for proforma in proformas:
        if proforma.status != ProformaStatus.EMESSO:
            continue
        if proforma.fic_id and (proforma.fic_id in fic_by_fic_id or proforma.fic_id in converted):
            continue
        contract = proforma.contract
        items.append(
            Item(
                key=f"proforma:{proforma.id}",
                kind="proforma",
                side="in",
                counterparty_id=contract.client_id,
                counterparty=contract.operator_name,
                number=proforma.fic_number,
                date=proforma.issue_date,
                due_date=proforma.due_date,
                total=proforma.amount_gross,
                paid=on_proforma.get(proforma.id, ZERO),
                centers={contract.shopping_center_id: contract.shopping_center.name},
                proforma=proforma,
                demo=demo.is_demo_proforma(proforma),
            )
        )
    return items


def _outgoing(db: Session) -> list[Item]:
    on_document = _bank_totals(db, BankMovement.document_id)
    expenses = db.scalars(
        select(Document).where(
            Document.direction == Direction.RECEIVED,
            Document.doc_type == "expense",
            Document.amount_gross > 0,
        )
    ).all()
    centers = _document_centers(db, [d.id for d in expenses])
    return [
        Item(
            key=f"spesa:{doc.id}",
            kind="spesa",
            side="out",
            counterparty_id=doc.counterparty_id,
            counterparty=doc.counterparty.name if doc.counterparty else "—",
            number=doc.number,
            date=doc.document_date,
            due_date=doc.due_date,
            total=doc.amount_gross,
            # Outgoing movements are negative on the bank statement.
            paid=max(doc.fic_paid, -on_document.get(doc.id, ZERO)),
            centers=centers.get(doc.id, {}),
        )
        for doc in expenses
    ]


def _document_centers(db: Session, ids: list[int]) -> dict[int, dict[int, str]]:
    found: dict[int, dict[int, str]] = defaultdict(dict)
    if not ids:
        return found
    rows = db.execute(
        select(DocumentLine.document_id, ShoppingCenter.id, ShoppingCenter.name)
        .join(LineAllocation, LineAllocation.document_line_id == DocumentLine.id)
        .join(ShoppingCenter, LineAllocation.shopping_center_id == ShoppingCenter.id)
        .where(DocumentLine.document_id.in_(ids))
        .distinct()
    ).all()
    for doc_id, center_id, name in rows:
        found[doc_id][center_id] = name
    return found


# --- Matching
# --------------------------------------------------------------------------


def words(text: str) -> set[str]:
    return {w for w in re.split(r"\W+", text.lower()) if len(w) >= 3} - GENERIC


def candidates(db: Session, movement: BankMovement, items: list[Item] | None = None) -> list[Item]:
    """The items this movement can pay, most likely first."""
    from app import demo

    side: Side = "in" if movement.amount > 0 else "out"
    if items is None:
        items = open_items(db, side, coverage_start(db))
    is_demo = movement.fingerprint in demo.statement_fingerprints()
    amount = abs(movement.amount)
    said = words(movement.description)
    cited = {n.lstrip("0") or "0" for n in CITED_NUMBER.findall(movement.description)}
    centers = match_centers(movement.description.lower(), load_rules(db).keywords)
    found = [
        i for i in items if i.side == side and i.demo == is_demo and i.date <= movement.booking_date
    ]

    def score(item: Item) -> tuple:
        return (
            bool(item.digits & cited),
            bool(words(item.counterparty) & said),
            bool(centers & item.centers.keys()),
            item.left == amount,
            -abs(item.left - amount),
            -(item.due_date or item.date).toordinal(),
        )

    return sorted(found, key=score, reverse=True)


def best_match(db: Session, movement: BankMovement, items: list[Item]) -> Item | None:
    """The document to match automatically, or None if there is any doubt."""
    amount = abs(movement.amount)
    said = words(movement.description)
    cited = {n.lstrip("0") or "0" for n in CITED_NUMBER.findall(movement.description)}
    centers = match_centers(movement.description.lower(), load_rules(db).keywords)
    pool = [i for i in candidates(db, movement, items) if i.left >= amount]

    def named(found: list[Item]) -> list[Item]:
        return [i for i in found if words(i.counterparty) & said]

    def narrow(found: list[Item]) -> list[Item]:
        """Among several candidates, first the named operator, then the center."""
        if len(found) > 1 and named(found):
            found = named(found)
        if len(found) > 1 and centers:
            in_center = [i for i in found if centers & i.centers.keys()]
            found = in_center or found
        return found

    if cited:
        # The reference says which document it pays: either that one or
        # nothing. If that number is not among the open documents (already
        # paid, too old, another account) we do not fall back on another
        # document of the same operator.
        numbered = narrow([i for i in pool if i.digits & cited])
        return numbered[0] if len(numbered) == 1 else None

    exact = [i for i in pool if i.left == amount]
    if len(exact) > 1:
        exact = named(exact)
        if len(exact) > 1 and centers:
            exact = [i for i in exact if centers & i.centers.keys()]
    if len(exact) == 1:
        return exact[0]
    if exact:
        return None

    partial = named([i for i in pool if i.left > amount])
    if len(partial) > 1 and centers:
        partial = [i for i in partial if centers & i.centers.keys()]
    return partial[0] if len(partial) == 1 else None


def link(db: Session, movement: BankMovement, key: str, method: str) -> Item:
    """Match the movement to the item `key` ("fattura:12"...)."""
    from app.bank import service

    if movement.matched:
        raise ProformaError("Il movimento è già abbinato")
    side: Side = "in" if movement.amount > 0 else "out"
    item = next((i for i in open_items(db, side, coverage_start(db)) if i.key == key), None)
    if item is None:
        raise ProformaError(
            "Documento non trovato tra quelli da incassare o da pagare"
            if side == "in"
            else "Documento non trovato tra quelli da pagare"
        )
    _attach(db, movement, item, method, service)
    return item


def _attach(db: Session, movement: BankMovement, item: Item, method: str, service) -> None:  # noqa: ANN001
    amount = abs(movement.amount)
    if amount > item.left:
        raise ProformaError(
            f"Il movimento ({service.euro(amount)}) supera quanto resta ({service.euro(item.left)})"
        )
    if item.proforma is not None and item.proforma.status == ProformaStatus.EMESSO:
        # Goes through the app proforma: it becomes paid when the total is
        # reached.
        service.link(db, movement, item.proforma, method)
        return
    kind, _, raw_id = item.key.partition(":")
    if kind == "proforma-fic":
        movement.fic_proforma_id = int(raw_id)
    else:
        movement.document_id = int(raw_id)
    movement.match_method = method
    db.flush()


def auto_match(db: Session, movement: BankMovement, items: list[Item]) -> Item | None:
    """Match automatically when there is a single candidate. Updates `items` (what is left)."""
    from app.bank import service

    if movement.matched or movement.amount == 0:
        return None
    item = best_match(db, movement, items)
    if item is None:
        return None
    _attach(db, movement, item, "automatico", service)
    item.paid += abs(movement.amount)
    return item
