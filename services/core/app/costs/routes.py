"""Fixed costs API (ADR-0022). Admin and accounting only."""

import base64
import binascii
import re
from datetime import date
from decimal import Decimal
from typing import Annotated, Self

from fastapi import APIRouter, HTTPException, Request, status
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import func, select

from app import audit
from app.attribution.routes import StaffUser, Year
from app.auth.dependencies import Db
from app.auth.sessions import client_ip
from app.costs import pdf_import, service
from app.costs.models import CostCategory, CostKind, FixedCost, Frequency

router = APIRouter(tags=["costi fissi"])

Name = Annotated[str, Field(min_length=1, max_length=80)]


class CategoryIn(BaseModel):
    name: Name


class CategoryOut(BaseModel):
    id: int
    name: str
    costs: int


class CostIn(BaseModel):
    description: Annotated[str, Field(min_length=1, max_length=200)]
    # An existing category or the name of a new one (created, or the one with
    # the same name is reused).
    category_id: int | None = None
    category_name: Annotated[str | None, Field(max_length=80)] = None
    amount: Annotated[Decimal, Field(gt=0, le=10_000_000, decimal_places=2)]
    kind: CostKind
    frequency: Frequency | None = None
    start_date: Annotated[date, Field(ge=date(2000, 1, 1), le=date(2100, 12, 31))]
    end_date: Annotated[date | None, Field(le=date(2100, 12, 31))] = None
    notes: Annotated[str | None, Field(max_length=2000)] = None

    @model_validator(mode="after")
    def coherent(self) -> Self:
        if (self.category_id is None) == (not (self.category_name or "").strip()):
            raise ValueError("Scegli una categoria oppure scrivine una nuova")
        if self.kind == CostKind.RICORRENTE:
            if self.frequency is None:
                raise ValueError("Un costo ricorrente ha bisogno della frequenza")
            if self.end_date and self.end_date < self.start_date:
                raise ValueError("La fine viene prima dell'inizio")
        else:
            # A one-off cost is a single date.
            self.frequency = None
            self.end_date = None
        return self


class CostOut(BaseModel):
    id: int
    description: str
    category_id: int
    category: str
    amount: Decimal
    kind: CostKind
    frequency: Frequency | None
    start_date: date
    end_date: date | None
    notes: str | None
    # How much it adds up to in the requested year and when it falls next.
    year_total: Decimal
    next_date: date | None
    # Where it comes from: "busta_paga", "f24" or nothing (typed by hand).
    source: str | None = None


class CategoryTotal(BaseModel):
    id: int
    name: str
    total: Decimal


class CostsOut(BaseModel):
    year: int
    total: Decimal
    previous_total: Decimal
    months: list[Decimal]
    categories: list[CategoryTotal]
    costs: list[CostOut]


def _category(db: Db, body: "CostIn | ImportChoice") -> CostCategory:
    if body.category_id is not None:
        category = db.get(CostCategory, body.category_id)
        if category is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Categoria non trovata")
        return category
    name = " ".join((body.category_name or "").split())
    existing = db.scalar(select(CostCategory).where(func.lower(CostCategory.name) == name.lower()))
    if existing:
        return existing
    category = CostCategory(name=name)
    db.add(category)
    db.flush()
    return category


def _out(cost: FixedCost, year: int, today: date) -> CostOut:
    return CostOut(
        id=cost.id,
        description=cost.description,
        category_id=cost.category_id,
        category=cost.category.name,
        amount=cost.amount,
        kind=cost.kind,
        frequency=cost.frequency,
        start_date=cost.start_date,
        end_date=cost.end_date,
        notes=cost.notes,
        year_total=service.cost_in_year(cost, year),
        next_date=service.next_date(cost, today),
        source=_source(cost),
    )


def _source(cost: FixedCost) -> str | None:
    if not cost.import_key:
        return None
    return "busta_paga" if cost.import_key.startswith("busta:") else "f24"


@router.get("/costs")
def list_costs(user: StaffUser, db: Db, year: Year) -> CostsOut:
    """The costs that fall in the year, with totals per month and per category."""
    today = date.today()
    costs = service.costs_between(db, date(year, 1, 1), date(year, 12, 31))
    rows = [_out(cost, year, today) for cost in costs]
    rows = [row for row in rows if row.year_total > 0]
    totals: dict[int, CategoryTotal] = {}
    for row in rows:
        item = totals.setdefault(
            row.category_id, CategoryTotal(id=row.category_id, name=row.category, total=Decimal(0))
        )
        item.total += row.year_total
    months = service.monthly(costs, year)
    return CostsOut(
        year=year,
        total=sum(months, Decimal(0)),
        previous_total=service.year_total(db, year - 1),
        months=months,
        categories=sorted(totals.values(), key=lambda c: c.total, reverse=True),
        costs=sorted(rows, key=lambda r: (r.category.lower(), r.description.lower())),
    )


@router.post("/costs", status_code=status.HTTP_201_CREATED)
def create_cost(body: CostIn, user: StaffUser, request: Request, db: Db) -> CostOut:
    cost = FixedCost(
        description=body.description.strip(),
        category=_category(db, body),
        amount=body.amount,
        kind=body.kind,
        frequency=body.frequency,
        start_date=body.start_date,
        end_date=body.end_date,
        notes=(body.notes or "").strip() or None,
    )
    db.add(cost)
    db.flush()
    audit.record(
        db,
        "fixed_cost_created",
        user=user,
        ip=client_ip(request),
        cost=cost.id,
        amount=str(cost.amount),
    )
    db.commit()
    db.refresh(cost)
    return _out(cost, body.start_date.year, date.today())


@router.put("/costs/{cost_id}")
def update_cost(cost_id: int, body: CostIn, user: StaffUser, request: Request, db: Db) -> CostOut:
    cost = db.get(FixedCost, cost_id)
    if cost is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Costo non trovato")
    cost.description = body.description.strip()
    cost.category = _category(db, body)
    cost.amount = body.amount
    cost.kind = body.kind
    cost.frequency = body.frequency
    cost.start_date = body.start_date
    cost.end_date = body.end_date
    cost.notes = (body.notes or "").strip() or None
    audit.record(
        db,
        "fixed_cost_updated",
        user=user,
        ip=client_ip(request),
        cost=cost.id,
        amount=str(cost.amount),
    )
    db.commit()
    db.refresh(cost)
    return _out(cost, body.start_date.year, date.today())


@router.delete("/costs/{cost_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_cost(cost_id: int, user: StaffUser, request: Request, db: Db) -> None:
    cost = db.get(FixedCost, cost_id)
    if cost is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Costo non trovato")
    description = cost.description
    db.delete(cost)
    audit.record(
        db, "fixed_cost_deleted", user=user, ip=client_ip(request), description=description
    )
    db.commit()


@router.get("/costs/categories")
def list_categories(user: StaffUser, db: Db) -> list[CategoryOut]:
    rows = db.execute(
        select(CostCategory, func.count(FixedCost.id))
        .outerjoin(FixedCost, FixedCost.category_id == CostCategory.id)
        .group_by(CostCategory.id)
        .order_by(func.lower(CostCategory.name))
    ).all()
    return [CategoryOut(id=c.id, name=c.name, costs=n) for c, n in rows]


@router.patch("/costs/categories/{category_id}")
def rename_category(
    category_id: int, body: CategoryIn, user: StaffUser, request: Request, db: Db
) -> CategoryOut:
    category = db.get(CostCategory, category_id)
    if category is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Categoria non trovata")
    name = " ".join(body.name.split())
    clash = db.scalar(
        select(CostCategory).where(
            func.lower(CostCategory.name) == name.lower(), CostCategory.id != category_id
        )
    )
    if clash:
        raise HTTPException(status.HTTP_409_CONFLICT, "Esiste già una categoria con questo nome")
    category.name = name
    audit.record(db, "cost_category_renamed", user=user, ip=client_ip(request), name=name)
    db.commit()
    count = db.scalar(select(func.count(FixedCost.id)).where(FixedCost.category_id == category_id))
    return CategoryOut(id=category.id, name=category.name, costs=count or 0)


@router.delete("/costs/categories/{category_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_category(category_id: int, user: StaffUser, request: Request, db: Db) -> None:
    category = db.get(CostCategory, category_id)
    if category is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Categoria non trovata")
    used = db.scalar(select(func.count(FixedCost.id)).where(FixedCost.category_id == category_id))
    if used:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "La categoria ha dei costi: spostali o cancellali prima"
        )
    name = category.name
    db.delete(category)
    audit.record(db, "cost_category_deleted", user=user, ip=client_ip(request), name=name)
    db.commit()


# --- Payslips and F24
# ----------------------------------------------------------

MAX_FILE_BYTES = 5 * 1024 * 1024
# Words that suggest a cost already typed by hand for the same thing.
SAME_THING = {"busta_paga": ("stipend", "personale", "busta"), "f24": ("f24", "contribut")}


class PdfIn(BaseModel):
    filename: Annotated[str, Field(min_length=1, max_length=255)]
    content_base64: Annotated[str, Field(min_length=1, max_length=MAX_FILE_BYTES * 4 // 3 + 4)]


class DetailOut(BaseModel):
    label: str
    amount: Decimal


class ImportItemOut(BaseModel):
    index: int
    kind: str
    person: str | None
    month: str  # "2026-10"
    month_label: str
    cost_date: date
    due_date: date | None
    amount: Decimal
    description: str
    details: list[DetailOut]
    # Already imported: not imported again.
    imported: bool
    # To check before importing (a similar cost already exists).
    warning: str | None


class ImportChoice(BaseModel):
    index: Annotated[int, Field(ge=0, le=pdf_import.MAX_PAGES)]
    description: Annotated[str, Field(min_length=1, max_length=200)]
    category_id: int | None = None
    category_name: Annotated[str | None, Field(max_length=80)] = None
    month: Annotated[str, Field(pattern=r"^20[0-9]{2}-(0[1-9]|1[0-2])$")]

    @model_validator(mode="after")
    def one_category(self) -> Self:
        if (self.category_id is None) == (not (self.category_name or "").strip()):
            raise ValueError("Scegli una categoria oppure scrivine una nuova")
        return self


class ImportIn(PdfIn):
    items: Annotated[list[ImportChoice], Field(min_length=1, max_length=pdf_import.MAX_PAGES)]


class ImportOut(BaseModel):
    created: int


def _read(body: PdfIn) -> list[pdf_import.Proposal]:
    try:
        raw = base64.b64decode(body.content_base64, validate=True)
    except (binascii.Error, ValueError):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "File non leggibile") from None
    if len(raw) > MAX_FILE_BYTES:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "Il file supera i 5 MB")
    try:
        return pdf_import.read(raw)
    except pdf_import.ReadError as error:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(error)) from None


def _warning(db: Db, proposal: pdf_import.Proposal) -> str | None:
    """Another cost in the same month that might be the same thing."""
    other = db.scalar(
        select(FixedCost.description)
        .where(FixedCost.import_key.startswith(proposal.same_month_prefix, autoescape=True))
        .limit(1)
    )
    if other:
        return (
            f"C'è già «{other}» di {proposal.month_label} con un importo diverso: "
            "se questa è una correzione, cancella prima quello vecchio."
        )
    words = SAME_THING[proposal.kind]
    span = (proposal.month, proposal.cost_date)
    for cost in service.costs_between(db, *span):
        if cost.kind != CostKind.RICORRENTE or not any(service.occurrences(cost, *span)):
            continue
        text = f"{cost.description} {cost.category.name}".lower()
        if any(word in text for word in words):
            return (
                f"In {proposal.month_label} c'è già il costo ricorrente «{cost.description}»: "
                "se è la stessa spesa, mettigli una data di fine per non contarla due volte."
            )
    return None


def _imported(db: Db, proposals: list[pdf_import.Proposal]) -> set[str]:
    keys = [p.key for p in proposals]
    return set(db.scalars(select(FixedCost.import_key).where(FixedCost.import_key.in_(keys))))


@router.post("/costs/imports/preview")
def preview_import(body: PdfIn, user: StaffUser, db: Db) -> list[ImportItemOut]:
    """What is in the PDF, without saving anything: name and category are chosen afterwards."""
    proposals = _read(body)
    done = _imported(db, proposals)
    return [
        ImportItemOut(
            index=i,
            kind=p.kind,
            person=p.person,
            month=f"{p.month:%Y-%m}",
            month_label=p.month_label,
            cost_date=p.cost_date,
            due_date=p.due_date,
            amount=p.amount,
            description=p.description,
            details=[DetailOut(label=d.label, amount=d.amount) for d in p.details],
            imported=p.key in done,
            warning=None if p.key in done else _warning(db, p),
        )
        for i, p in enumerate(proposals)
    ]


@router.post("/costs/imports", status_code=status.HTTP_201_CREATED)
def confirm_import(body: ImportIn, user: StaffUser, request: Request, db: Db) -> ImportOut:
    """Create the chosen costs. The PDF is read again here: amounts and
    fingerprints come from the file, not from the browser.
    """
    proposals = _read(body)
    if len({c.index for c in body.items}) != len(body.items):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Lo stesso documento due volte")
    if any(c.index >= len(proposals) for c in body.items):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Il file è cambiato: ricaricalo")
    done = _imported(db, proposals)
    for choice in body.items:
        proposal = proposals[choice.index]
        if proposal.key in done:
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                f"«{proposal.description}» di {proposal.month_label} è già stato importato",
            )
        year, month = (int(part) for part in choice.month.split("-"))
        db.add(
            FixedCost(
                description=" ".join(choice.description.split()),
                category=_category(db, choice),
                amount=proposal.amount,
                kind=CostKind.OCCASIONALE,
                frequency=None,
                start_date=pdf_import.month_end(date(year, month, 1)),
                end_date=None,
                notes=proposal.notes()[:2000],
                import_key=proposal.key,
            )
        )
        db.flush()
    # No names or amounts of people in the audit log: only how many and of
    # which type.
    filename = re.sub(r"[^\w.\- ]", "_", body.filename)[:255]
    audit.record(
        db,
        "fixed_costs_imported",
        user=user,
        ip=client_ip(request),
        filename=filename,
        kind=",".join(sorted({proposals[c.index].kind for c in body.items})),
        created=len(body.items),
    )
    db.commit()
    return ImportOut(created=len(body.items))
