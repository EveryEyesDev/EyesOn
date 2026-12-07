"""Importing movements and matching them to proformas (ADR-0009)."""

import hashlib
from collections import Counter
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.auth.models import User
from app.bank import outstanding
from app.bank.models import BankImport, BankMovement
from app.bank.parser import ParsedMovement, parse
from app.proforma.models import Proforma, ProformaStatus
from app.proforma.service import ProformaError, change_status

ZERO = Decimal("0")


def fingerprint(movement: ParsedMovement, occurrence: int) -> str:
    # occurrence tells apart two identical movements on the same day (e.g. two
    # identical transfers from the same operator): they are not a duplicate.
    key = f"{movement.booking_date}|{movement.amount}|{movement.description}|{occurrence}"
    return hashlib.sha256(key.encode()).hexdigest()


def import_file(
    db: Session, raw: bytes, filename: str, user: User
) -> tuple[BankImport, int, list[Proforma]]:
    """Import the file. Returns the import, how many payments were matched
    automatically and the proformas that are fully paid with this file.
    """
    movements = parse(raw)
    record = BankImport(filename=filename, imported_by=user.id)
    db.add(record)
    db.flush()

    seen: Counter[tuple] = Counter()
    existing = set(db.scalars(select(BankMovement.fingerprint)).all())
    added = []
    for movement in movements:
        key = (movement.booking_date, movement.amount, movement.description)
        seen[key] += 1
        mark = fingerprint(movement, seen[key])
        if mark in existing:
            record.duplicate_rows += 1
            continue
        existing.add(mark)
        row = BankMovement(
            import_id=record.id,
            booking_date=movement.booking_date,
            amount=movement.amount,
            description=movement.description,
            fingerprint=mark,
        )
        db.add(row)
        added.append(row)
    record.new_rows = len(added)
    db.flush()
    paid: list[Proforma] = []
    matched = 0
    # Open items are computed once: every match updates them.
    start = outstanding.coverage_start(db)
    items = outstanding.open_items(db, "in", start) + outstanding.open_items(db, "out", start)
    for row in added:
        if outstanding.auto_match(db, row, items):
            matched += 1
            if row.proforma and row.proforma.status == ProformaStatus.PAGATO:
                paid.append(row.proforma)
    return record, matched, paid


def paid_amounts(db: Session, proforma_ids: list[int]) -> dict[int, Decimal]:
    """How much has arrived for each proforma: the sum of its payments."""
    if not proforma_ids:
        return {}
    rows = db.execute(
        select(BankMovement.proforma_id, func.sum(BankMovement.amount))
        .where(BankMovement.proforma_id.in_(proforma_ids))
        .group_by(BankMovement.proforma_id)
    ).all()
    return {proforma_id: total for proforma_id, total in rows}


def link(db: Session, movement: BankMovement, proforma: Proforma, method: str) -> None:
    if movement.amount <= 0:
        raise ProformaError("Si abbinano ai proforma solo le entrate")
    if movement.proforma_id is not None:
        raise ProformaError("Il movimento è già abbinato a un proforma")
    if proforma.status != ProformaStatus.EMESSO:
        raise ProformaError("Si abbinano solo proforma emessi e non ancora pagati del tutto")
    left = proforma.amount_gross - paid_amounts(db, [proforma.id]).get(proforma.id, ZERO)
    if movement.amount > left:
        # One transfer for two proformas, or a mistake: a movement pays a
        # single proforma. It is marked by hand from the proforma.
        raise ProformaError(
            f"L'incasso ({euro(movement.amount)}) supera quanto resta da pagare ({euro(left)})"
        )
    movement.proforma = proforma
    movement.match_method = method
    db.flush()
    if movement.amount == left:
        # Fully paid: the date is the one of the last payment.
        change_status(proforma, ProformaStatus.PAGATO, movement.booking_date)
        db.flush()


def unlink(db: Session, movement: BankMovement) -> None:
    proforma = movement.proforma
    if proforma is None:
        raise ProformaError("Il movimento non è abbinato")
    movement.proforma = None
    movement.match_method = None
    db.flush()
    if proforma.status == ProformaStatus.PAGATO:
        # Without this payment it is no longer fully paid: back to "emesso".
        change_status(proforma, ProformaStatus.EMESSO, None)
    db.flush()


def euro(amount: Decimal) -> str:
    # Italian style, as in the pages: 1.220,00 €.
    text = f"{amount:,.2f}".replace(",", " ").replace(".", ",").replace(" ", ".")
    return f"{text} €"
