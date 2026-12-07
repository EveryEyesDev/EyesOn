"""API of proformas and their template (ADR-0024)."""

from datetime import date
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import extract, select

from app import audit
from app.auth.dependencies import Db, require_role
from app.auth.models import Role, User
from app.auth.sessions import client_ip
from app.bank.service import paid_amounts
from app.contracts.models import Contract
from app.fic import connection
from app.fic.client import FicError
from app.fic.routes import FicFactory
from app.proforma import service
from app.proforma.models import Proforma, ProformaStatus

router = APIRouter(tags=["proforma"])

StaffUser = Annotated[User, Depends(require_role(Role.ADMIN, Role.AMMINISTRAZIONE))]


class ProformaOut(BaseModel):
    id: int
    contract_id: int
    operator_name: str
    shopping_center: str
    status: ProformaStatus
    description: str
    issue_date: date
    due_date: date
    amount_net: Decimal
    vat_rate: Decimal
    amount_gross: Decimal
    fic_number: str | None
    paid_on: date | None
    # How much has already arrived from the bank statement: with a deposit it
    # is less than the total and the proforma stays "emesso".
    paid_amount: Decimal = Decimal("0")


class PreviewCustomer(BaseModel):
    id: int
    name: str
    vat_number: str | None
    tax_code: str | None


class ProformaPreview(BaseModel):
    """What would be sent to Fatture in Cloud by pressing "Emetti"."""

    proforma: ProformaOut
    contract_status: str
    customer: PreviewCustomer | None
    amount_vat: Decimal
    notes: str
    # Demo contract: issuing is simulated, no Fatture in Cloud.
    demo: bool
    fic_connected: bool
    # Why it cannot be issued yet; empty if everything is ready.
    problems: list[str]


class GenerateRequest(BaseModel):
    split: Literal["unico", "per_periodo"] = "unico"


class StatusRequest(BaseModel):
    status: ProformaStatus
    paid_on: date | None = None


class SettingsIO(BaseModel):
    vat_rate: Annotated[Decimal, Field(ge=0, le=100, decimal_places=2)]
    fic_vat_id: Annotated[int, Field(ge=0)]
    payment_days: Annotated[int, Field(ge=0, le=365)]
    line_template: Annotated[str, Field(min_length=1, max_length=1000)]
    notes: Annotated[str, Field(max_length=5000)] = ""


def _out(p: Proforma, paid: Decimal | None = None) -> ProformaOut:
    return ProformaOut(
        id=p.id,
        contract_id=p.contract_id,
        operator_name=p.contract.operator_name,
        shopping_center=p.contract.shopping_center.name,
        status=p.status,
        description=p.description,
        issue_date=p.issue_date,
        due_date=p.due_date,
        amount_net=p.amount_net,
        vat_rate=p.vat_rate,
        amount_gross=p.amount_gross,
        fic_number=p.fic_number,
        paid_on=p.paid_on,
        paid_amount=paid or Decimal("0"),
    )


def _get(db: Db, proforma_id: int) -> Proforma:
    proforma = db.get(Proforma, proforma_id)
    if proforma is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Proforma non trovato")
    return proforma


@router.get("/proforma")
def list_proforma(
    user: StaffUser,
    db: Db,
    year: Annotated[int, Query(ge=2020, le=2100)],
    contract_id: int | None = None,
) -> list[ProformaOut]:
    query = (
        select(Proforma)
        .where(extract("year", Proforma.issue_date) == year)
        .order_by(Proforma.due_date.desc(), Proforma.id.desc())
    )
    if contract_id:
        query = query.where(Proforma.contract_id == contract_id)
    proformas = db.scalars(query).all()
    # Payments of every proforma in a single read.
    paid = paid_amounts(db, [p.id for p in proformas])
    return [_out(p, paid.get(p.id)) for p in proformas]


@router.post("/contracts/{contract_id}/proforma", status_code=status.HTTP_201_CREATED)
def generate(
    contract_id: int, body: GenerateRequest, user: StaffUser, request: Request, db: Db
) -> list[ProformaOut]:
    contract = db.get(Contract, contract_id)
    if contract is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Contratto non trovato")
    try:
        created = service.generate(db, contract, body.split, date.today())
    except service.ProformaError as error:
        raise HTTPException(status.HTTP_409_CONFLICT, str(error)) from None
    audit.record(
        db,
        "proforma_generated",
        user=user,
        ip=client_ip(request),
        contract=contract.id,
        count=len(created),
    )
    db.commit()
    return [_out(p) for p in created]


@router.get("/proforma/{proforma_id}/preview")
def preview(proforma_id: int, user: StaffUser, db: Db) -> ProformaPreview:
    """Preview before issuing: read only, does not call FIC."""
    proforma = _get(db, proforma_id)
    customer = proforma.contract.client
    demo = service.is_demo(proforma)
    fic_connected = connection.get_connection(db) is not None
    problems = []
    if proforma.status != ProformaStatus.BOZZA:
        problems.append("Il proforma non è più in bozza: è già stato emesso o annullato")
    elif not demo:
        if customer is None or customer.fic_id is None:
            problems.append(service.MISSING_CLIENT)
        if not fic_connected:
            problems.append("Fatture in Cloud non è collegato (pagina Integrazioni)")
    document = service.fic_document(db, proforma)
    db.commit()  # get_settings may create the default template
    return ProformaPreview(
        proforma=_out(proforma),
        contract_status=proforma.contract.status.value,
        customer=PreviewCustomer(
            id=customer.id,
            name=customer.name,
            vat_number=customer.vat_number,
            tax_code=customer.tax_code,
        )
        if customer
        else None,
        amount_vat=proforma.amount_gross - proforma.amount_net,
        notes=document["notes"] or "",
        demo=demo,
        fic_connected=fic_connected,
        problems=problems,
    )


@router.post("/proforma/{proforma_id}/emit")
def emit(
    proforma_id: int, user: StaffUser, request: Request, db: Db, fic_factory: FicFactory
) -> ProformaOut:
    proforma = _get(db, proforma_id)
    client = fic_factory()
    try:
        service.emit(db, client, proforma)
    except service.ProformaError as error:
        raise HTTPException(status.HTTP_409_CONFLICT, str(error)) from None
    except FicError as error:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(error)) from None
    finally:
        client.close()
    audit.record(
        db,
        "proforma_emitted",
        user=user,
        ip=client_ip(request),
        proforma=proforma.id,
        fic_number=proforma.fic_number,
    )
    db.commit()
    return _out(proforma)


@router.post("/proforma/{proforma_id}/status")
def change_status(
    proforma_id: int, body: StatusRequest, user: StaffUser, request: Request, db: Db
) -> ProformaOut:
    proforma = _get(db, proforma_id)
    try:
        service.change_status(proforma, body.status, body.paid_on)
    except service.ProformaError as error:
        raise HTTPException(status.HTTP_409_CONFLICT, str(error)) from None
    audit.record(
        db,
        "proforma_status",
        user=user,
        ip=client_ip(request),
        proforma=proforma.id,
        status=body.status,
    )
    db.commit()
    return _out(proforma)


@router.get("/proforma-settings")
def get_settings(user: StaffUser, db: Db) -> SettingsIO:
    settings = service.get_settings(db)
    db.commit()
    return SettingsIO.model_validate(settings, from_attributes=True)


@router.put("/proforma-settings")
def update_settings(body: SettingsIO, user: StaffUser, request: Request, db: Db) -> SettingsIO:
    settings = service.get_settings(db)
    for field, value in body.model_dump().items():
        setattr(settings, field, value)
    audit.record(db, "proforma_settings_updated", user=user, ip=client_ip(request))
    db.commit()
    return SettingsIO.model_validate(settings, from_attributes=True)
