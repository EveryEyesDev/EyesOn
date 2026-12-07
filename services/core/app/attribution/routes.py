"""API of the dashboard and of the "to assign" queue (ADR-0007)."""

from datetime import date
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import delete, exists, extract, func, select
from sqlalchemy.orm import selectinload

from app import audit
from app.attribution import dashboard, engine
from app.attribution.models import (
    CategoryRule,
    CounterpartyRule,
    DocumentAssignment,
    LineAllocation,
    Method,
)
from app.auth.dependencies import Db, require_role
from app.auth.models import Role, User
from app.auth.sessions import client_ip
from app.contracts.models import ShoppingCenter
from app.fic.models import Counterparty, Direction, Document, DocumentLine

router = APIRouter(tags=["dashboard"])

StaffUser = Annotated[User, Depends(require_role(Role.ADMIN, Role.AMMINISTRAZIONE))]
Year = Annotated[int, Query(ge=2020, le=2100)]


class Kpi(BaseModel):
    revenue: Decimal
    cost: Decimal
    # Of which company fixed costs (ADR-0022).
    fixed_cost: Decimal = Decimal("0")
    margin: Decimal
    unattributed_revenue: Decimal
    unattributed_cost: Decimal
    # Recharges, services and fees: kept apart, out of the margins.
    other_revenue: Decimal
    other_cost: Decimal
    # Overheads: no center on purpose, not part of "to assign".
    overhead_revenue: Decimal
    overhead_cost: Decimal
    # The same figures for the comparison period (empty without a comparison).
    previous_revenue: Decimal | None
    previous_cost: Decimal | None
    previous_margin: Decimal | None


class CenterFigures(BaseModel):
    id: int
    name: str
    revenue: Decimal
    cost: Decimal
    margin: Decimal
    other_revenue: Decimal
    other_cost: Decimal
    previous_margin: Decimal | None


class OperatorFigures(BaseModel):
    name: str
    revenue: Decimal
    cost_share: Decimal
    margin: Decimal
    previous_margin: Decimal | None


class SectorFigures(BaseModel):
    name: str
    revenue: Decimal
    cost_share: Decimal
    margin: Decimal
    previous_margin: Decimal | None


class MonthFigures(BaseModel):
    month: str  # "2026-03"
    revenue: Decimal
    cost: Decimal
    fixed_cost: Decimal = Decimal("0")
    margin: Decimal
    previous_margin: Decimal | None
    partial: bool


class DashboardOut(BaseModel):
    start: date
    end: date
    compare: dashboard.Compare
    compare_start: date | None
    compare_end: date | None
    missing_years: list[int]
    kpi: Kpi
    centers: list[CenterFigures]
    operators: list[OperatorFigures]
    sectors: list[SectorFigures]
    months: list[MonthFigures]


class UnassignedDocument(BaseModel):
    id: int
    direction: str
    number: str | None
    document_date: date
    counterparty_id: int | None
    counterparty: str | None
    amount_net: Decimal
    lines: list[str]


class Assignment(BaseModel):
    document_id: int
    # Empty: overheads, the document belongs to no center.
    shopping_center_id: int | None
    # True: "this customer or supplier always goes to this center" (rule).
    remember: bool = False


class RecomputeRequest(BaseModel):
    year: Annotated[int, Field(ge=2020, le=2100)]


class RuleOut(BaseModel):
    id: int
    counterparty: str
    shopping_center: str
    # Empty: valid for every year.
    year: int | None = None


class RuleIn(BaseModel):
    counterparty_id: int
    # Empty: "always overheads".
    shopping_center_id: int | None
    # Empty: every year; otherwise only the documents of that year.
    year: Annotated[int | None, Field(ge=2020, le=2100)] = None


class SupplierInfo(BaseModel):
    name: str
    # In how many centers the app put this supplier's expenses during the year:
    # a mall management company can run many of them.
    centers: int


class CategoryOut(BaseModel):
    category: str
    documents: int
    amount: Decimal
    # On how many documents the category actually decided: the others name the
    # center in the text, which counts more.
    decided: int
    suppliers: list[SupplierInfo]
    # "auto": the app decides from the center keywords; "center": center picked
    # by hand; "none": the category does not point to a center.
    choice: Literal["auto", "center", "none"]
    shopping_center_id: int | None
    # The center the app would use on its own, and the centers named when there
    # is more than one (then it does not choose on its own).
    suggested: str | None
    ambiguous: list[str]


class CategoryChoice(BaseModel):
    category: Annotated[str, Field(min_length=1, max_length=255)]
    choice: Literal["auto", "center", "none"]
    shopping_center_id: int | None = None


@router.get("/dashboard")
def get_dashboard(
    user: StaffUser,
    db: Db,
    start: Annotated[date | None, Query()] = None,
    end: Annotated[date | None, Query()] = None,
    year: Annotated[int | None, Query(ge=2020, le=2100)] = None,
    compare: Annotated[dashboard.Compare, Query()] = dashboard.Compare.YEAR,
) -> DashboardOut:
    """The figures of a period (from/to, even across years) or of a whole year,
    compared with another period. With no parameters: the current year.
    """
    today = date.today()
    if start is None or end is None:
        chosen = year or today.year
        start, end = date(chosen, 1, 1), date(chosen, 12, 31)
    if end < start:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "La data di fine è prima dell'inizio"
        )
    if (end - start).days > dashboard.LONGEST_PERIOD_DAYS:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Periodo troppo lungo")
    # "Whole period" starts from the year of the first imported document: no
    # years of empty months before it.
    first = dashboard.first_document_date(db)
    if first and start < date(first.year, 1, 1) <= end:
        start = date(first.year, 1, 1)
    return DashboardOut.model_validate(dashboard.build(db, start, end, compare, today))


@router.get("/attribution/unassigned")
def unassigned(user: StaffUser, db: Db, year: Year) -> list[UnassignedDocument]:
    """Documents of the year with no line attributed: the queue to assign."""
    attributed = exists().where(
        LineAllocation.document_line_id == DocumentLine.id, DocumentLine.document_id == Document.id
    )
    documents = db.scalars(
        select(Document)
        # The lines of all the documents in a single read, not one per
        # document.
        .options(selectinload(Document.lines))
        .where(extract("year", Document.document_date) == year, ~attributed)
        .order_by(Document.amount_net.desc())
    ).all()
    # Overheads belong to no center: nothing to assign.
    rules = engine.load_rules(db)
    documents = [doc for doc in documents if not engine.is_overhead(doc, rules)][:500]
    return [
        UnassignedDocument(
            id=doc.id,
            direction=doc.direction.value,
            number=doc.number,
            document_date=doc.document_date,
            counterparty_id=doc.counterparty_id,
            counterparty=doc.counterparty.name if doc.counterparty else None,
            amount_net=doc.amount_net,
            lines=[line.description for line in doc.lines[:5]],
        )
        for doc in documents
    ]


@router.post("/attribution/assign", status_code=status.HTTP_204_NO_CONTENT)
def assign(body: Assignment, user: StaffUser, request: Request, db: Db) -> None:
    document = db.get(Document, body.document_id)
    center = db.get(ShoppingCenter, body.shopping_center_id) if body.shopping_center_id else None
    if document is None or (body.shopping_center_id is not None and center is None):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Documento o centro non trovato")
    center_id = center.id if center else None

    if body.remember:
        if document.counterparty_id is None:
            raise HTTPException(
                status.HTTP_400_BAD_REQUEST, "Il documento non ha cliente o fornitore"
            )
        # "Always overheads" is fine for anyone; "always this center" is not,
        # if the counterparty works in several centers.
        if center and engine.in_many_centers(
            db, document.counterparty_id, document.document_date.year
        ):
            # The rule would send the invoices of the other centers to the same
            # center too: here only the document is assigned.
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                "Questo operatore lavora in più centri: associa solo questo documento",
            )
        rule = db.scalar(
            select(CounterpartyRule).where(
                CounterpartyRule.counterparty_id == document.counterparty_id,
                CounterpartyRule.year.is_(None),
            )
        ) or CounterpartyRule(counterparty_id=document.counterparty_id)
        rule.shopping_center_id = center_id
        db.add(rule)
    else:
        choice = db.scalar(
            select(DocumentAssignment).where(DocumentAssignment.document_id == document.id)
        ) or DocumentAssignment(document_id=document.id)
        choice.shopping_center_id = center_id
        db.add(choice)
    db.flush()
    engine.recompute(db, document.document_date.year)
    audit.record(
        db,
        "attribution_assigned",
        user=user,
        ip=client_ip(request),
        document=document.id,
        center=center.name if center else "spese generali",
        remember=body.remember,
    )
    db.commit()


@router.post("/attribution/recompute")
def recompute(body: RecomputeRequest, user: StaffUser, db: Db) -> dict[str, int]:
    remaining = engine.recompute(db, body.year)
    db.commit()
    return {"unassigned": remaining}


@router.get("/attribution/rules")
def list_rules(user: StaffUser, db: Db) -> list[RuleOut]:
    rows = db.execute(
        select(CounterpartyRule.id, Counterparty.name, ShoppingCenter.name, CounterpartyRule.year)
        .join(Counterparty, CounterpartyRule.counterparty_id == Counterparty.id)
        .outerjoin(ShoppingCenter, CounterpartyRule.shopping_center_id == ShoppingCenter.id)
        .order_by(Counterparty.name, CounterpartyRule.year.nulls_first())
    ).all()
    return [
        RuleOut(id=i, counterparty=c, shopping_center=s or engine.OVERHEAD_LABEL, year=y)
        for i, c, s, y in rows
    ]


@router.post("/attribution/rules", status_code=status.HTTP_204_NO_CONTENT)
def save_rule(body: RuleIn, user: StaffUser, request: Request, db: Db) -> None:
    """A rule picked from the page, without going through a document to assign:
    useful for suppliers the app already puts on a center (through the FIC
    category, for example) that belong somewhere else.
    """
    party = db.get(Counterparty, body.counterparty_id)
    center = db.get(ShoppingCenter, body.shopping_center_id) if body.shopping_center_id else None
    if party is None or (body.shopping_center_id is not None and center is None):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Cliente, fornitore o centro non trovato")
    if center is not None:
        years = (
            [body.year]
            if body.year
            else db.scalars(
                select(extract("year", Document.document_date))
                .where(Document.counterparty_id == party.id)
                .distinct()
            ).all()
        )
        # Same check as the manual assignment.
        if any(engine.in_many_centers(db, party.id, int(year)) for year in years):
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                "Questo operatore lavora in più centri: una regola sola sbaglierebbe",
            )
    rule = db.scalar(
        select(CounterpartyRule).where(
            CounterpartyRule.counterparty_id == party.id,
            CounterpartyRule.year.is_(None)
            if body.year is None
            else CounterpartyRule.year == body.year,
        )
    ) or CounterpartyRule(counterparty_id=party.id, year=body.year)
    rule.shopping_center_id = center.id if center else None
    db.add(rule)
    db.flush()
    engine.recompute(db)
    audit.record(
        db,
        "attribution_rule_saved",
        user=user,
        ip=client_ip(request),
        counterparty=party.id,
        center=center.name if center else "spese generali",
        year=body.year,
    )
    db.commit()


@router.delete("/attribution/rules/{rule_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_rule(rule_id: int, user: StaffUser, request: Request, db: Db) -> None:
    deleted = db.execute(delete(CounterpartyRule).where(CounterpartyRule.id == rule_id)).rowcount
    if not deleted:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Regola non trovata")
    engine.recompute(db)
    audit.record(db, "attribution_rule_deleted", user=user, ip=client_ip(request), rule=rule_id)
    db.commit()


@router.get("/attribution/categories")
def list_categories(user: StaffUser, db: Db, year: Year) -> list[CategoryOut]:
    """The categories given to expenses on FIC in the year, with the center the
    app derives from them.
    """
    rows = db.execute(
        select(Document.category, func.count(Document.id), func.sum(Document.amount_net))
        .where(
            Document.direction == Direction.RECEIVED,
            Document.category.is_not(None),
            extract("year", Document.document_date) == year,
        )
        .group_by(Document.category)
    ).all()
    # The same category written in two ways ("LOCAZIONI" and "locazioni") is
    # one.
    merged: dict[str, list] = {}
    for category, count, amount in rows:
        key = engine.category_key(category)
        entry = merged.setdefault(key, [category, 0, Decimal("0")])
        entry[1] += count
        entry[2] += amount or Decimal("0")

    in_year = extract("year", Document.document_date) == year
    decided: dict[str, int] = {}
    for category, count in db.execute(
        select(Document.category, func.count(func.distinct(Document.id)))
        .join(DocumentLine, DocumentLine.document_id == Document.id)
        .join(LineAllocation, LineAllocation.document_line_id == DocumentLine.id)
        .where(in_year, LineAllocation.method == Method.CATEGORY)
        .group_by(Document.category)
    ).all():
        key = engine.category_key(category)
        decided[key] = decided.get(key, 0) + count
    centers_of = dict(
        db.execute(
            select(
                Document.counterparty_id,
                func.count(func.distinct(LineAllocation.shopping_center_id)),
            )
            .join(DocumentLine, DocumentLine.document_id == Document.id)
            .join(LineAllocation, LineAllocation.document_line_id == DocumentLine.id)
            .where(in_year, Document.direction == Direction.RECEIVED)
            .group_by(Document.counterparty_id)
        ).all()
    )
    suppliers: dict[str, dict[int, str]] = {}
    for category, party_id, name in db.execute(
        select(Document.category, Counterparty.id, Counterparty.name)
        .join(Counterparty, Document.counterparty_id == Counterparty.id)
        .where(in_year, Document.direction == Direction.RECEIVED, Document.category.is_not(None))
        .distinct()
    ).all():
        suppliers.setdefault(engine.category_key(category), {})[party_id] = name

    rules = engine.load_rules(db)
    names = dict(db.execute(select(ShoppingCenter.id, ShoppingCenter.name)).all())
    result = []
    for key, (label, count, amount) in merged.items():
        found = engine.match_centers(key, rules.keywords)
        if key not in rules.category:
            choice, center_id = "auto", None
        elif rules.category[key] is None:
            choice, center_id = "none", None
        else:
            choice, center_id = "center", rules.category[key]
        result.append(
            CategoryOut(
                category=label,
                documents=count,
                amount=amount,
                decided=decided.get(key, 0),
                suppliers=[
                    SupplierInfo(name=name, centers=centers_of.get(party_id, 0))
                    for party_id, name in sorted(
                        suppliers.get(key, {}).items(), key=lambda item: item[1]
                    )
                ],
                choice=choice,
                shopping_center_id=center_id,
                suggested=names.get(next(iter(found))) if len(found) == 1 else None,
                ambiguous=sorted(names[c] for c in found) if len(found) > 1 else [],
            )
        )
    result.sort(key=lambda c: c.amount, reverse=True)
    return result


@router.put("/attribution/categories", status_code=status.HTTP_204_NO_CONTENT)
def set_category(body: CategoryChoice, user: StaffUser, request: Request, db: Db) -> None:
    """The choice for a category, made once: from now on it applies at every
    sync to the documents whose text does not name a center.
    """
    key = engine.category_key(body.category)
    if body.choice == "center":
        if (
            body.shopping_center_id is None
            or db.get(ShoppingCenter, body.shopping_center_id) is None
        ):
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Centro non trovato")
    db.execute(delete(CategoryRule).where(CategoryRule.category == key))
    if body.choice != "auto":
        center = body.shopping_center_id if body.choice == "center" else None
        db.add(CategoryRule(category=key, shopping_center_id=center))
    db.flush()
    engine.recompute(db)
    audit.record(
        db,
        "category_rule_set",
        user=user,
        ip=client_ip(request),
        category=key,
        choice=body.choice,
        center=body.shopping_center_id,
    )
    db.commit()
