"""API of shopping centers, contracts, contract templates and forecast (ADR-0024)."""

from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app import audit
from app.attribution import engine
from app.auth.dependencies import CurrentUser, Db, require_role
from app.auth.models import Role, User
from app.auth.sessions import client_ip
from app.contracts.calc import Totals, contract_totals, is_temporary, scaled, year_share
from app.contracts.models import (
    Contract,
    ContractPeriod,
    ContractStatus,
    ContractTemplate,
    ShoppingCenter,
)
from app.contracts.pdf import LABELS, PLACEHOLDERS, contract_pdf
from app.contracts.schemas import (
    CenterIn,
    CenterOut,
    ClientLink,
    ContractIn,
    ContractOut,
    CounterpartyOut,
    ForecastRow,
    PeriodOut,
    PlaceholderOut,
    StatusChange,
    TemplateIn,
    TemplateOut,
    TotalsOut,
)
from app.fic.models import Counterparty

router = APIRouter(tags=["contratti"])

StaffUser = Annotated[User, Depends(require_role(Role.ADMIN, Role.AMMINISTRAZIONE))]


# --- Shopping centers -------------------------------------------------------


@router.get("/centers")
def list_centers(user: StaffUser, db: Db) -> list[CenterOut]:
    counts = dict(
        db.execute(
            select(Contract.shopping_center_id, func.count(Contract.id)).group_by(
                Contract.shopping_center_id
            )
        ).all()
    )
    centers = db.scalars(select(ShoppingCenter).order_by(ShoppingCenter.name)).all()
    return [_center_out(center, counts.get(center.id, 0)) for center in centers]


@router.post("/centers", status_code=status.HTTP_201_CREATED)
def create_center(body: CenterIn, user: StaffUser, request: Request, db: Db) -> CenterOut:
    center = ShoppingCenter()
    _apply_center(db, center, body)
    db.add(center)
    _flush_or_conflict(db, "Esiste già un centro con questo nome")
    # Keywords and supplier change how invoices are attributed.
    engine.recompute(db)
    audit.record(db, "center_created", user=user, ip=client_ip(request), center=center.name)
    db.commit()
    return _center_out(center, 0)


@router.put("/centers/{center_id}")
def update_center(
    center_id: int, body: CenterIn, user: StaffUser, request: Request, db: Db
) -> CenterOut:
    center = _get(db, ShoppingCenter, center_id, "Centro commerciale non trovato")
    _apply_center(db, center, body)
    _flush_or_conflict(db, "Esiste già un centro con questo nome")
    engine.recompute(db)
    audit.record(db, "center_updated", user=user, ip=client_ip(request), center=center.name)
    db.commit()
    count = db.scalar(
        select(func.count(Contract.id)).where(Contract.shopping_center_id == center.id)
    )
    return _center_out(center, count or 0)


@router.get("/counterparties")
def list_counterparties(
    user: StaffUser, db: Db, supplier: bool | None = None
) -> list[CounterpartyOut]:
    """Customers and suppliers imported from FIC, to link them to centers and contracts."""
    query = select(Counterparty).order_by(Counterparty.name)
    if supplier is not None:
        query = query.where(Counterparty.is_supplier == supplier)
    return [
        CounterpartyOut(id=c.id, name=c.name, is_supplier=c.is_supplier, vat_number=c.vat_number)
        for c in db.scalars(query).all()
    ]


# --- Contracts
# ------------------------------------------------------------------


@router.get("/contracts")
def list_contracts(
    user: StaffUser,
    db: Db,
    center_id: int | None = None,
    year: Annotated[int | None, Query(ge=2020, le=2100)] = None,
) -> list[ContractOut]:
    query = select(Contract).order_by(Contract.start_date.desc(), Contract.id.desc())
    if center_id:
        query = query.where(Contract.shopping_center_id == center_id)
    if year:
        query = query.where(*_overlaps_year(year))
    return [_contract_out(contract) for contract in db.scalars(query).all()]


@router.get("/contracts/{contract_id}")
def get_contract(contract_id: int, user: StaffUser, db: Db) -> ContractOut:
    return _contract_out(_get(db, Contract, contract_id, "Contratto non trovato"))


@router.post("/contracts", status_code=status.HTTP_201_CREATED)
def create_contract(body: ContractIn, user: StaffUser, request: Request, db: Db) -> ContractOut:
    contract = Contract()
    _apply_contract(db, contract, body)
    # Added to the session only now that it is complete: the checks in
    # _apply_contract run queries, and before each query SQLAlchemy would flush
    # a still empty contract (autoflush), breaking the required fields.
    db.add(contract)
    db.flush()
    audit.record(
        db,
        "contract_created",
        user=user,
        ip=client_ip(request),
        contract=contract.id,
        operator=contract.operator_name,
    )
    db.commit()
    return _contract_out(contract)


@router.put("/contracts/{contract_id}")
def update_contract(
    contract_id: int, body: ContractIn, user: StaffUser, request: Request, db: Db
) -> ContractOut:
    contract = _get(db, Contract, contract_id, "Contratto non trovato")
    if contract.status in (ContractStatus.DA_FIRMARE, ContractStatus.FIRMATO):
        # A sent or signed contract cannot change: the signed text must match
        # the data in the app. Cancel it and create a new one.
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Il contratto è in firma o firmato: non si può modificare"
        )
    _apply_contract(db, contract, body)
    db.flush()
    audit.record(db, "contract_updated", user=user, ip=client_ip(request), contract=contract.id)
    db.commit()
    return _contract_out(contract)


@router.put("/contracts/{contract_id}/client")
def link_client(
    contract_id: int, body: ClientLink, user: StaffUser, request: Request, db: Db
) -> ContractOut:
    """Link the Fatture in Cloud customer to a signed contract too: the
    customer is not part of the signed text, it is only used as the proforma
    addressee. Everything else in a signed contract stays locked.
    """
    contract = _get(db, Contract, contract_id, "Contratto non trovato")
    _check_client(db, body.client_id)
    contract.client_id = body.client_id
    db.flush()
    db.refresh(contract)
    audit.record(
        db,
        "contract_client_linked",
        user=user,
        ip=client_ip(request),
        contract=contract.id,
        client=body.client_id,
    )
    db.commit()
    return _contract_out(contract)


@router.post("/contracts/{contract_id}/status")
def change_status(
    contract_id: int, body: StatusChange, user: StaffUser, request: Request, db: Db
) -> ContractOut:
    contract = _get(db, Contract, contract_id, "Contratto non trovato")
    if contract.status == ContractStatus.DA_FIRMARE:
        # Otherwise the YouSign request would stay open and a "signed" coming
        # from the webhook would change a contract that is already cancelled.
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Il contratto è in firma: prima annulla la firma"
        )
    if contract.status == ContractStatus.FIRMATO and body.status == ContractStatus.BOZZA:
        raise HTTPException(status.HTTP_409_CONFLICT, "Un contratto firmato non torna in bozza")
    contract.status = body.status
    audit.record(
        db,
        "contract_status",
        user=user,
        ip=client_ip(request),
        contract=contract.id,
        status=body.status,
    )
    db.commit()
    return _contract_out(contract)


@router.get("/contracts/{contract_id}/pdf")
def download_pdf(contract_id: int, user: StaffUser, db: Db) -> Response:
    contract = _get(db, Contract, contract_id, "Contratto non trovato")
    template = contract.template or db.scalar(
        select(ContractTemplate).order_by(ContractTemplate.id)
    )
    if template is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Nessun modello di contratto disponibile")
    return Response(
        contract_pdf(contract, template.body, date.today()),
        media_type="application/pdf",
        # File name without user data: no characters to clean in the header
        # (header injection).
        headers={"Content-Disposition": f'attachment; filename="contratto-{contract.id}.pdf"'},
    )


# --- Spots and markets
# ----------------------------------------------------------


@router.get("/spot")
def list_spot(user: CurrentUser, db: Db) -> list[ContractOut]:
    """Temporary positions still running or upcoming, closest end date first.
    Visible to the operator role too (ADR-0004).
    """
    query = (
        select(Contract)
        .where(Contract.status != ContractStatus.ANNULLATO, Contract.end_date >= date.today())
        .order_by(Contract.end_date)
    )
    return [_contract_out(c) for c in db.scalars(query).all() if is_temporary(c)]


# --- Forecast
# -------------------------------------------------------------------


@router.get("/forecast")
def forecast(
    user: StaffUser, db: Db, year: Annotated[int, Query(ge=2020, le=2100)]
) -> list[ForecastRow]:
    """The spreadsheet summary: cost, sale, profit and Christmas extra per center."""
    return compute_forecast(db, year)


def compute_forecast(db: Db, year: int) -> list[ForecastRow]:
    # Separate function because the dashboard uses it too
    # (app/attribution/dashboard.py).
    contracts = db.scalars(
        select(Contract).where(Contract.status != ContractStatus.ANNULLATO, *_overlaps_year(year))
    ).all()
    rows: dict[int, ForecastRow] = {}
    sums: dict[int, Totals] = {}
    for contract in contracts:
        center = contract.shopping_center
        if center.id not in rows:
            rows[center.id] = ForecastRow(
                shopping_center_id=center.id,
                shopping_center=center.name,
                contracts=0,
                totals=TotalsOut(**vars(Totals())),
            )
            sums[center.id] = Totals()
        rows[center.id].contracts += 1
        # Only the part of the contract that falls in the year: a market from
        # November to January must not count in full in both years.
        sums[center.id].add(scaled(contract_totals(contract), year_share(contract, year)))
    for center_id, row in rows.items():
        row.totals = TotalsOut(**vars(sums[center_id]))
    return sorted(rows.values(), key=lambda row: row.totals.margin, reverse=True)


# --- Contract templates
# ---------------------------------------------------------


@router.get("/contract-templates")
def list_templates(user: StaffUser, db: Db) -> list[TemplateOut]:
    templates = db.scalars(select(ContractTemplate).order_by(ContractTemplate.name)).all()
    return [TemplateOut(id=t.id, name=t.name, body=t.body) for t in templates]


@router.get("/contract-templates/placeholders")
def list_placeholders(user: StaffUser) -> list[PlaceholderOut]:
    return [
        PlaceholderOut(key=key, label=LABELS[key], description=text)
        for key, text in PLACEHOLDERS.items()
    ]


@router.post("/contract-templates", status_code=status.HTTP_201_CREATED)
def create_template(body: TemplateIn, user: StaffUser, request: Request, db: Db) -> TemplateOut:
    template = ContractTemplate(name=body.name, body=body.body)
    db.add(template)
    _flush_or_conflict(db, "Esiste già un modello con questo nome")
    audit.record(db, "template_created", user=user, ip=client_ip(request), template=template.name)
    db.commit()
    return TemplateOut(id=template.id, name=template.name, body=template.body)


@router.put("/contract-templates/{template_id}")
def update_template(
    template_id: int, body: TemplateIn, user: StaffUser, request: Request, db: Db
) -> TemplateOut:
    template = _get(db, ContractTemplate, template_id, "Modello non trovato")
    template.name, template.body = body.name, body.body
    _flush_or_conflict(db, "Esiste già un modello con questo nome")
    audit.record(db, "template_updated", user=user, ip=client_ip(request), template=template.name)
    db.commit()
    return TemplateOut(id=template.id, name=template.name, body=template.body)


# --- Helpers
# --------------------------------------------------------------------


def _overlaps_year(year: int):
    # A contract counts in the year if its period touches it, even partially.
    return (Contract.start_date <= date(year, 12, 31), Contract.end_date >= date(year, 1, 1))


def _get(db: Db, model, item_id: int, message: str):
    item = db.get(model, item_id)
    if item is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, message)
    return item


def _flush_or_conflict(db: Db, message: str) -> None:
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, message) from None


def _apply_center(db: Db, center: ShoppingCenter, body: CenterIn) -> None:
    if body.supplier_id is not None:
        supplier = _get(db, Counterparty, body.supplier_id, "Fornitore non trovato")
        if not supplier.is_supplier:
            raise HTTPException(
                status.HTTP_400_BAD_REQUEST, "La controparte scelta non è un fornitore"
            )
    center.name = body.name.strip()
    center.city = body.city
    # Clean keywords: lowercase, trimmed, no duplicates.
    words = [w.strip().lower() for w in body.keywords.split("|")]
    center.keywords = "|".join(dict.fromkeys(w for w in words if w))
    center.supplier_id = body.supplier_id
    center.is_active = body.is_active


def _check_client(db: Db, client_id: int | None) -> None:
    if client_id is not None:
        client = _get(db, Counterparty, client_id, "Cliente non trovato")
        if client.is_supplier:
            raise HTTPException(
                status.HTTP_400_BAD_REQUEST, "La controparte scelta non è un cliente"
            )


def _apply_contract(db: Db, contract: Contract, body: ContractIn) -> None:
    _get(db, ShoppingCenter, body.shopping_center_id, "Centro commerciale non trovato")
    if body.template_id is not None:
        _get(db, ContractTemplate, body.template_id, "Modello non trovato")
    _check_client(db, body.client_id)
    for field in (
        "shopping_center_id",
        "operator_name",
        "operator_email",
        "client_id",
        "kind",
        "location",
        "start_date",
        "end_date",
        "template_id",
        "notes",
    ):
        setattr(contract, field, getattr(body, field))
    # All periods are replaced: the old ones are deleted on their own
    # (delete-orphan), like invoice lines.
    contract.periods = [
        ContractPeriod(position=position, **period.model_dump())
        for position, period in enumerate(body.periods)
    ]


def _center_out(center: ShoppingCenter, contracts: int) -> CenterOut:
    return CenterOut(
        id=center.id,
        name=center.name,
        city=center.city,
        keywords=center.keywords,
        supplier_id=center.supplier_id,
        supplier_name=center.supplier.name if center.supplier else None,
        is_active=center.is_active,
        contracts=contracts,
    )


def _contract_out(contract: Contract) -> ContractOut:
    return ContractOut(
        id=contract.id,
        shopping_center_id=contract.shopping_center_id,
        shopping_center=contract.shopping_center.name,
        operator_name=contract.operator_name,
        operator_email=contract.operator_email,
        client_id=contract.client_id,
        client_name=contract.client.name if contract.client else None,
        kind=contract.kind,
        status=contract.status,
        location=contract.location,
        start_date=contract.start_date,
        end_date=contract.end_date,
        template_id=contract.template_id,
        notes=contract.notes,
        temporary=is_temporary(contract),
        periods=[
            PeriodOut(
                id=p.id,
                label=p.label,
                weeks=p.weeks,
                pricing=p.pricing,
                purchase_price=p.purchase_price,
                sale_price=p.sale_price,
                is_christmas=p.is_christmas,
            )
            for p in contract.periods
        ],
        totals=TotalsOut(**vars(contract_totals(contract))),
    )
