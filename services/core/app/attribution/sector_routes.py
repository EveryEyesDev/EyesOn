"""API of sectors, positions and lines to review (ADR-0007, ADR-0025)."""

from datetime import date
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import delete, extract, func, select
from sqlalchemy.exc import IntegrityError

from app import audit
from app.attribution import engine, positions
from app.attribution.lines import LineKind
from app.attribution.models import CounterpartySector, LineAllocation, PositionChoice, Sector
from app.attribution.routes import StaffUser, Year
from app.auth.dependencies import Db
from app.auth.sessions import client_ip
from app.contracts.models import ShoppingCenter
from app.fic.models import Counterparty, Direction, Document, DocumentLine

router = APIRouter(tags=["merceologie"])

# The lines to review can be many in the first year: we show a reasonable
# number at a time, biggest first.
REVIEW_LIMIT = 300


class SectorIn(BaseModel):
    name: Annotated[str, Field(min_length=1, max_length=80)]
    # Keywords separated by "|", e.g. "velluto|lumio". Usually brand names.
    keywords: Annotated[str, Field(max_length=2000)] = ""


class SectorOut(SectorIn):
    id: int
    operators: int


class OperatorSectorIn(BaseModel):
    sector_id: int | None


class OperatorOut(BaseModel):
    counterparty_id: int
    name: str
    sector_id: int | None
    lines: int
    lines_without_sector: int
    revenue: Decimal


class PositionOut(BaseModel):
    operator: str
    counterparty_id: int | None
    center: str
    center_id: int
    brand: str | None
    sector: str | None
    kind: positions.PositionKind
    start: date | None
    end: date | None
    days: int
    ongoing: bool
    amount: Decimal
    # Type chosen by hand from the Spot page, not derived from the invoices.
    chosen: bool = False


class PositionKindIn(BaseModel):
    """A position is identified by operator, center, brand and start date."""

    counterparty_id: int
    center_id: int
    brand: Annotated[str | None, Field(max_length=255)] = None
    start: date | None
    # Empty: back to what the invoices say.
    kind: Literal["fisso", "temporaneo"] | None


class ReviewLine(BaseModel):
    line_id: int
    document_id: int
    number: str | None
    document_date: date
    counterparty: str | None
    description: str
    amount: Decimal
    centers: list[str]
    problems: list[str]


@router.get("/sectors")
def list_sectors(user: StaffUser, db: Db) -> list[SectorOut]:
    counts = dict(
        db.execute(
            select(CounterpartySector.sector_id, func.count(CounterpartySector.id)).group_by(
                CounterpartySector.sector_id
            )
        ).all()
    )
    return [
        SectorOut(id=s.id, name=s.name, keywords=s.keywords, operators=counts.get(s.id, 0))
        for s in db.scalars(select(Sector).order_by(Sector.name)).all()
    ]


@router.post("/sectors", status_code=status.HTTP_201_CREATED)
def create_sector(body: SectorIn, user: StaffUser, request: Request, db: Db) -> SectorOut:
    sector = Sector()
    _apply(sector, body)
    db.add(sector)
    _flush_or_conflict(db)
    engine.recompute(db)
    audit.record(db, "sector_created", user=user, ip=client_ip(request), sector=sector.name)
    db.commit()
    return SectorOut(id=sector.id, name=sector.name, keywords=sector.keywords, operators=0)


@router.put("/sectors/{sector_id}")
def update_sector(
    sector_id: int, body: SectorIn, user: StaffUser, request: Request, db: Db
) -> SectorOut:
    sector = _get_sector(db, sector_id)
    _apply(sector, body)
    _flush_or_conflict(db)
    engine.recompute(db)
    audit.record(db, "sector_updated", user=user, ip=client_ip(request), sector=sector.name)
    db.commit()
    count = db.scalar(
        select(func.count(CounterpartySector.id)).where(CounterpartySector.sector_id == sector.id)
    )
    return SectorOut(id=sector.id, name=sector.name, keywords=sector.keywords, operators=count or 0)


@router.delete("/sectors/{sector_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_sector(sector_id: int, user: StaffUser, request: Request, db: Db) -> None:
    sector = _get_sector(db, sector_id)
    db.delete(sector)
    db.flush()
    engine.recompute(db)
    audit.record(db, "sector_deleted", user=user, ip=client_ip(request), sector=sector.name)
    db.commit()


@router.get("/sectors/operators")
def list_operators(user: StaffUser, db: Db, year: Year) -> list[OperatorOut]:
    """Operators with rent lines in the year: how many lines have a sector and
    which sector was chosen for the operator.
    """
    rows = db.execute(
        select(
            Counterparty.id,
            Counterparty.name,
            func.count(DocumentLine.id),
            func.count(DocumentLine.id).filter(DocumentLine.sector_id.is_(None)),
            func.sum(DocumentLine.net_amount),
        )
        .join(Document, Document.counterparty_id == Counterparty.id)
        .join(DocumentLine, DocumentLine.document_id == Document.id)
        .where(
            Document.direction == Direction.ISSUED,
            DocumentLine.kind == LineKind.CANONE,
            extract("year", Document.document_date) == year,
        )
        .group_by(Counterparty.id, Counterparty.name)
        .order_by(Counterparty.name)
    ).all()
    chosen = dict(
        db.execute(select(CounterpartySector.counterparty_id, CounterpartySector.sector_id)).all()
    )
    return [
        OperatorOut(
            counterparty_id=party,
            name=name,
            sector_id=chosen.get(party),
            lines=lines,
            lines_without_sector=missing,
            revenue=revenue or Decimal("0"),
        )
        for party, name, lines, missing, revenue in rows
    ]


@router.put("/sectors/operators/{counterparty_id}", status_code=status.HTTP_204_NO_CONTENT)
def set_operator_sector(
    counterparty_id: int, body: OperatorSectorIn, user: StaffUser, request: Request, db: Db
) -> None:
    """The operator's sector, chosen once: from now on it applies to all their
    lines that do not mention a known brand.
    """
    party = db.get(Counterparty, counterparty_id)
    if party is None or party.is_supplier:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Operatore non trovato")
    db.execute(
        delete(CounterpartySector).where(CounterpartySector.counterparty_id == counterparty_id)
    )
    if body.sector_id is not None:
        sector = _get_sector(db, body.sector_id)
        db.add(CounterpartySector(counterparty_id=counterparty_id, sector_id=sector.id))
    db.flush()
    engine.recompute(db)
    audit.record(
        db,
        "operator_sector_set",
        user=user,
        ip=client_ip(request),
        counterparty=counterparty_id,
        sector=body.sector_id,
    )
    db.commit()


@router.get("/positions")
def list_positions(
    user: StaffUser,
    db: Db,
    year: Year,
    kind: Annotated[positions.PositionKind | None, Query()] = None,
) -> list[PositionOut]:
    found = positions.build(db, year)
    return [PositionOut(**p) for p in found if kind is None or p["kind"] == kind]


@router.put("/positions/kind", status_code=status.HTTP_204_NO_CONTENT)
def choose_position_kind(body: PositionKindIn, user: StaffUser, request: Request, db: Db) -> None:
    """Fixed instead of temporary (or the other way round) when the invoices
    are misleading: a yearly contract invoiced for just a few months, for
    example. The position moves from Spot to fixed positions (ADR-0025).
    """
    if db.get(Counterparty, body.counterparty_id) is None or (
        db.get(ShoppingCenter, body.center_id) is None
    ):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Operatore o centro non trovato")
    brand = body.brand or ""
    choice = db.scalar(
        select(PositionChoice).where(
            PositionChoice.counterparty_id == body.counterparty_id,
            PositionChoice.shopping_center_id == body.center_id,
            PositionChoice.brand == brand,
            PositionChoice.start.is_(None)
            if body.start is None
            else PositionChoice.start == body.start,
        )
    )
    if body.kind is None:
        if choice is not None:
            db.delete(choice)
    else:
        choice = choice or PositionChoice(
            counterparty_id=body.counterparty_id,
            shopping_center_id=body.center_id,
            brand=brand,
            start=body.start,
        )
        choice.kind = body.kind
        db.add(choice)
    audit.record(
        db,
        "position_kind_chosen",
        user=user,
        ip=client_ip(request),
        counterparty=body.counterparty_id,
        center=body.center_id,
        start=body.start.isoformat() if body.start else None,
        kind=body.kind or "automatico",
    )
    db.commit()


@router.get("/attribution/review")
def review(user: StaffUser, db: Db, year: Year) -> list[ReviewLine]:
    """Issued rent lines that the app cannot fully read: no sector, no period,
    split across several centers.
    """
    lines = db.execute(
        select(DocumentLine, Document)
        .join(Document, DocumentLine.document_id == Document.id)
        .where(
            Document.direction == Direction.ISSUED,
            DocumentLine.kind == LineKind.CANONE,
            DocumentLine.net_amount != 0,
            extract("year", Document.document_date) == year,
        )
    ).all()
    centers_by_line: dict[int, list[str]] = {}
    for line_id, name in db.execute(
        select(LineAllocation.document_line_id, ShoppingCenter.name)
        .join(ShoppingCenter, LineAllocation.shopping_center_id == ShoppingCenter.id)
        .where(LineAllocation.document_line_id.in_([line.id for line, _ in lines]))
    ).all():
        centers_by_line.setdefault(line_id, []).append(name)

    result = []
    for line, document in lines:
        centers = sorted(set(centers_by_line.get(line.id, [])))
        problems = []
        if not centers:
            problems.append("senza centro")
        elif len(centers) > 1:
            problems.append("divisa tra più centri")
        if line.sector_id is None:
            problems.append("senza merceologia")
        if line.period_start is None and not line.christmas and line.net_amount > 0:
            problems.append("senza periodo")
        if problems:
            result.append(
                ReviewLine(
                    line_id=line.id,
                    document_id=document.id,
                    number=document.number,
                    document_date=document.document_date,
                    counterparty=document.counterparty.name if document.counterparty else None,
                    description=line.description,
                    amount=line.net_amount,
                    centers=centers,
                    problems=problems,
                )
            )
    result.sort(key=lambda r: abs(r.amount), reverse=True)
    return result[:REVIEW_LIMIT]


def _apply(sector: Sector, body: SectorIn) -> None:
    sector.name = body.name.strip()
    words = [w.strip().lower() for w in body.keywords.split("|")]
    sector.keywords = "|".join(dict.fromkeys(w for w in words if w))


def _get_sector(db: Db, sector_id: int) -> Sector:
    sector = db.get(Sector, sector_id)
    if sector is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Merceologia non trovata")
    return sector


def _flush_or_conflict(db: Db) -> None:
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Esiste già una merceologia con questo nome"
        ) from None
