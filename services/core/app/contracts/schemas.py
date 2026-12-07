from datetime import date
from decimal import Decimal
from typing import Annotated

from pydantic import BaseModel, Field, model_validator

from app.auth.schemas import Email
from app.contracts.models import ContractKind, ContractStatus, Pricing

Name = Annotated[str, Field(min_length=1, max_length=120)]
# Non-negative amounts with at most 2 decimals, up to 999 million.
Amount = Annotated[Decimal, Field(ge=0, le=Decimal("999999999.99"), decimal_places=2)]


class CenterIn(BaseModel):
    name: Name
    city: Annotated[str, Field(max_length=120)] | None = None
    # Keywords separated by "|", e.g. "ametista|bologna".
    keywords: Annotated[str, Field(max_length=2000)] = ""
    supplier_id: int | None = None
    is_active: bool = True


class CenterOut(CenterIn):
    id: int
    supplier_name: str | None
    contracts: int


class PeriodIn(BaseModel):
    label: Annotated[str, Field(min_length=1, max_length=80)]
    weeks: Annotated[Decimal, Field(gt=0, le=60, decimal_places=2)]
    pricing: Pricing = Pricing.SETTIMANALE
    purchase_price: Amount
    sale_price: Amount
    is_christmas: bool = False


class TotalsOut(BaseModel):
    weeks: Decimal
    cost: Decimal
    sale: Decimal
    margin: Decimal
    christmas_extra: Decimal


class ContractIn(BaseModel):
    shopping_center_id: int
    operator_name: Annotated[str, Field(min_length=1, max_length=255)]
    operator_email: Email | None = None
    client_id: int | None = None
    kind: ContractKind
    location: Annotated[str, Field(max_length=255)] | None = None
    start_date: date
    end_date: date
    template_id: int | None = None
    notes: Annotated[str, Field(max_length=5000)] | None = None
    periods: Annotated[list[PeriodIn], Field(min_length=1, max_length=20)]

    @model_validator(mode="after")
    def dates_in_order(self) -> "ContractIn":
        if self.end_date < self.start_date:
            raise ValueError("La data di fine è prima della data di inizio")
        return self


class PeriodOut(PeriodIn):
    id: int


class ContractOut(BaseModel):
    id: int
    shopping_center_id: int
    shopping_center: str
    operator_name: str
    operator_email: str | None
    client_id: int | None
    # The name of the linked FIC customer: visible even on a signed contract.
    client_name: str | None = None
    kind: ContractKind
    status: ContractStatus
    location: str | None
    start_date: date
    end_date: date
    template_id: int | None
    notes: str | None
    temporary: bool
    periods: list[PeriodOut]
    totals: TotalsOut


class ClientLink(BaseModel):
    # The Fatture in Cloud customer the proformas are addressed to; null
    # unlinks it.
    client_id: int | None


class StatusChange(BaseModel):
    # By hand you can only cancel or go back to draft; "da firmare" and
    # "firmato" are set by the e-signature flow (ADR-0010).
    status: ContractStatus

    @model_validator(mode="after")
    def manual_only(self) -> "StatusChange":
        if self.status not in (ContractStatus.BOZZA, ContractStatus.ANNULLATO):
            raise ValueError("Lo stato di firma lo aggiorna la firma elettronica")
        return self


class TemplateIn(BaseModel):
    name: Name
    body: Annotated[str, Field(min_length=1, max_length=50000)]


class TemplateOut(TemplateIn):
    id: int


class PlaceholderOut(BaseModel):
    key: str
    # How it is written in the text, without brackets: "Operatore" ->
    # [Operatore].
    label: str
    description: str


class ForecastRow(BaseModel):
    shopping_center_id: int
    shopping_center: str
    contracts: int
    totals: TotalsOut


class CounterpartyOut(BaseModel):
    id: int
    name: str
    is_supplier: bool
    vat_number: str | None
