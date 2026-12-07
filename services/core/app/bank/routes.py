"""Bank statement API (ADR-0009)."""

import base64
import binascii
import re
from datetime import date
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import extract, select

from app import audit
from app.auth.dependencies import Db, require_role
from app.auth.models import Role, User
from app.auth.sessions import client_ip
from app.bank import fixed_costs, outstanding, service
from app.bank.models import BankMovement
from app.bank.parser import StatementError
from app.costs.models import CostKind
from app.fic.models import Direction
from app.notifications import events
from app.proforma.models import Proforma, ProformaStatus
from app.proforma.service import ProformaError

router = APIRouter(tags=["estratto conto"])

StaffUser = Annotated[User, Depends(require_role(Role.ADMIN, Role.AMMINISTRAZIONE))]

# 5 MB of file: a year of movements of a business account fits easily.
MAX_FILE_BYTES = 5 * 1024 * 1024


class ImportRequest(BaseModel):
    filename: Annotated[str, Field(min_length=1, max_length=255)]
    # The file arrives base64-encoded inside the JSON: no multipart upload, and
    # the backend detects the text encoding (UTF-8 or Windows-1252).
    content_base64: Annotated[str, Field(min_length=1, max_length=MAX_FILE_BYTES * 4 // 3 + 4)]


class ImportResult(BaseModel):
    new_rows: int
    duplicate_rows: int
    matched: int


class MovementOut(BaseModel):
    id: int
    booking_date: date
    amount: Decimal
    description: str
    proforma_id: int | None
    # Matched to something: proforma, invoice, expense or FIC proforma.
    matched: bool
    # "Fattura n. 12/A · Operatore Uno Srl": what the movement pays.
    match_label: str | None
    match_method: str | None
    # The one-off cost was born from this movement: unlinking removes it.
    creates_cost: bool = False


class LinkRequest(BaseModel):
    # An app proforma or an item of the receivables or payables lists:
    # "fattura:12", "spesa:40"...
    proforma_id: int | None = None
    # For fixed costs also the installment day: "costo:7:2026-11-27".
    item: Annotated[
        str | None,
        Field(max_length=40, pattern=r"^[a-z-]+:[0-9]+(:[0-9]{4}-[0-9]{2}-[0-9]{2})?$"),
    ] = None


class ItemOut(BaseModel):
    key: str
    kind: str
    counterparty: str
    number: str | None
    date: date
    due_date: date | None
    total: Decimal
    paid: Decimal
    left: Decimal
    centers: list[str]
    # Days overdue (0 if not due yet).
    overdue_days: int


class OpenItemsOut(BaseModel):
    # From when documents are considered: two months before the first uploaded
    # movement, or January 1 if there are none.
    since: date
    has_movements: bool
    items: list[ItemOut]


class CostItemOut(BaseModel):
    """A fixed cost installment that an outgoing movement can pay."""

    key: str
    description: str
    category: str
    kind: str
    date: date
    amount: Decimal
    left: Decimal


class OccasionalCostIn(BaseModel):
    description: Annotated[str, Field(min_length=1, max_length=200)]
    category_id: int | None = None
    category_name: Annotated[str | None, Field(max_length=80)] = None


def _label(m: BankMovement) -> str | None:
    if m.proforma:
        number = f" n. {m.proforma.fic_number}" if m.proforma.fic_number else ""
        return f"Proforma{number} · {m.proforma.contract.operator_name}"
    if m.document:
        kind = "Fattura" if m.document.direction == Direction.ISSUED else "Spesa"
        number = f" n. {m.document.number}" if m.document.number else ""
        party = m.document.counterparty.name if m.document.counterparty else "—"
        return f"{kind}{number} · {party}"
    if m.fic_proforma:
        number = f" n. {m.fic_proforma.number}" if m.fic_proforma.number else ""
        party = m.fic_proforma.counterparty.name if m.fic_proforma.counterparty else "—"
        return f"Proforma{number} · {party}"
    if m.fixed_cost:
        cost = m.fixed_cost
        if cost.kind == CostKind.RICORRENTE and m.cost_date:
            return f"Costo fisso · {cost.description} · rata del {m.cost_date:%d/%m/%Y}"
        return f"Costo occasionale · {cost.description}"
    return None


def _out(m: BankMovement) -> MovementOut:
    return MovementOut(
        id=m.id,
        booking_date=m.booking_date,
        amount=m.amount,
        description=m.description,
        proforma_id=m.proforma_id,
        matched=m.matched,
        match_label=_label(m),
        match_method=m.match_method,
        creates_cost=bool(m.fixed_cost and m.fixed_cost.from_bank),
    )


def _item_out(item: outstanding.Item, today: date) -> ItemOut:
    due = item.due_date or item.date
    return ItemOut(
        key=item.key,
        kind=item.kind,
        counterparty=item.counterparty,
        number=item.number,
        date=item.date,
        due_date=item.due_date,
        total=item.total,
        paid=item.paid,
        left=item.left,
        centers=sorted(item.centers.values()),
        overdue_days=max(0, (today - due).days),
    )


@router.post("/bank/imports", status_code=status.HTTP_201_CREATED)
def import_statement(
    body: ImportRequest, user: StaffUser, request: Request, db: Db
) -> ImportResult:
    try:
        raw = base64.b64decode(body.content_base64, validate=True)
    except (binascii.Error, ValueError):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "File non leggibile") from None
    if len(raw) > MAX_FILE_BYTES:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "Il file supera i 5 MB")
    # The file name ends up in the audit log: keep only harmless characters.
    filename = re.sub(r"[^\w.\- ]", "_", body.filename)[:255]
    try:
        record, matched, paid = service.import_file(db, raw, filename, user)
    except StatementError as error:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(error)) from None
    audit.record(
        db,
        "bank_import",
        user=user,
        ip=client_ip(request),
        filename=filename,
        new_rows=record.new_rows,
        matched=matched,
    )
    db.commit()
    events.proformas_paid(db, paid, actor=user)
    return ImportResult(
        new_rows=record.new_rows, duplicate_rows=record.duplicate_rows, matched=matched
    )


@router.get("/bank/movements")
def list_movements(
    user: StaffUser,
    db: Db,
    year: Annotated[int, Query(ge=2020, le=2100)],
    only_unmatched_income: bool = False,
) -> list[MovementOut]:
    query = (
        select(BankMovement)
        .where(extract("year", BankMovement.booking_date) == year)
        .order_by(BankMovement.booking_date.desc(), BankMovement.id.desc())
        .limit(1000)
    )
    movements = [_out(m) for m in db.scalars(query).all()]
    if only_unmatched_income:
        movements = [m for m in movements if m.amount > 0 and not m.matched]
    return movements


@router.get("/bank/open-items")
def open_items(user: StaffUser, db: Db, side: Annotated[outstanding.Side, Query()]) -> OpenItemsOut:
    """Receivables (side=in) or payables (side=out)."""
    # Without uploaded movements we do not know what went through the bank:
    # only the current year is considered, with what FIC says.
    since = outstanding.coverage_start(db) or date(date.today().year, 1, 1)
    today = date.today()
    return OpenItemsOut(
        since=since,
        has_movements=outstanding.coverage_start(db) is not None,
        items=[_item_out(i, today) for i in outstanding.open_items(db, side, since)],
    )


@router.get("/bank/cost-items")
def cost_items(
    user: StaffUser, db: Db, year: Annotated[int, Query(ge=2020, le=2100)]
) -> list[CostItemOut]:
    """Fixed cost installments of the year (with some margin before and after)
    still to pay: the year's outgoing movements can pay them.
    """
    start = date(year, 1, 1) - fixed_costs.BEFORE
    end = date(year, 12, 31) + fixed_costs.AFTER
    return [
        CostItemOut(
            key=f"costo:{cost.id}:{when.isoformat()}",
            description=cost.description,
            category=cost.category.name,
            kind=cost.kind,
            date=when,
            amount=cost.amount,
            left=left,
        )
        for cost, when, left in fixed_costs.installments(db, start, end)
    ]


@router.post("/bank/movements/{movement_id}/occasional-cost")
def occasional_cost(
    movement_id: int, body: OccasionalCostIn, user: StaffUser, request: Request, db: Db
) -> MovementOut:
    """The movement creates a one-off cost, already matched."""
    movement = _movement(db, movement_id)
    try:
        cost = fixed_costs.create_occasional(
            db,
            movement,
            description=body.description,
            category_id=body.category_id,
            category_name=body.category_name,
        )
    except ProformaError as error:
        raise HTTPException(status.HTTP_409_CONFLICT, str(error)) from None
    audit.record(
        db,
        "bank_occasional_cost",
        user=user,
        ip=client_ip(request),
        movement=movement.id,
        cost=cost.id,
    )
    db.commit()
    return _out(movement)


@router.get("/bank/movements/{movement_id}/candidates")
def movement_candidates(movement_id: int, user: StaffUser, db: Db) -> list[ItemOut]:
    """The items the movement can pay, most likely first (for manual matching)."""
    movement = _movement(db, movement_id)
    today = date.today()
    found = outstanding.candidates(db, movement)
    return [_item_out(i, today) for i in found if i.left >= abs(movement.amount)][:30]


def _movement(db: Db, movement_id: int) -> BankMovement:
    movement = db.get(BankMovement, movement_id)
    if movement is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Movimento non trovato")
    return movement


@router.post("/bank/movements/{movement_id}/link")
def link(
    movement_id: int, body: LinkRequest, user: StaffUser, request: Request, db: Db
) -> MovementOut:
    movement = _movement(db, movement_id)
    if (body.proforma_id is None) == (body.item is None):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Indica un proforma oppure un documento")
    if body.proforma_id is not None and db.get(Proforma, body.proforma_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Proforma non trovato")
    try:
        if body.proforma_id is not None:
            service.link(db, movement, db.get(Proforma, body.proforma_id), "manuale")
        elif (body.item or "").startswith("costo:"):
            _, cost_id, when = (body.item or "").split(":")
            fixed_costs.link(db, movement, int(cost_id), date.fromisoformat(when), "manuale")
        else:
            outstanding.link(db, movement, body.item or "", "manuale")
    except ProformaError as error:
        raise HTTPException(status.HTTP_409_CONFLICT, str(error)) from None
    audit.record(
        db,
        "bank_link",
        user=user,
        ip=client_ip(request),
        movement=movement.id,
        target=body.item or f"proforma:{body.proforma_id}",
    )
    db.commit()
    if movement.proforma and movement.proforma.status == ProformaStatus.PAGATO:
        events.proformas_paid(db, [movement.proforma], actor=user)
    return _out(movement)


@router.post("/bank/movements/{movement_id}/unlink")
def unlink(movement_id: int, user: StaffUser, request: Request, db: Db) -> MovementOut:
    movement = _movement(db, movement_id)
    try:
        if movement.proforma_id is not None:
            service.unlink(db, movement)
        elif movement.fixed_cost_id is not None:
            # A cost born from this movement goes away with it.
            fixed_costs.unlink(db, movement)
        elif movement.matched:
            movement.document_id = None
            movement.fic_proforma_id = None
            movement.match_method = None
            db.flush()
        else:
            raise ProformaError("Il movimento non è abbinato")
    except ProformaError as error:
        raise HTTPException(status.HTTP_409_CONFLICT, str(error)) from None
    audit.record(db, "bank_unlink", user=user, ip=client_ip(request), movement=movement.id)
    db.commit()
    return _out(movement)
