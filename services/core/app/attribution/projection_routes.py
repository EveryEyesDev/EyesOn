"""API of the Projections section (ADR-0021)."""

from datetime import date
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, Query
from pydantic import BaseModel

from app.attribution import projections
from app.attribution.routes import StaffUser, Year
from app.auth.dependencies import Db

router = APIRouter(tags=["proiezioni"])


class Amounts(BaseModel):
    revenue: Decimal
    cost: Decimal
    margin: Decimal
    count: int


class Actual(BaseModel):
    revenue: Decimal
    cost: Decimal
    margin: Decimal
    advance_margin: Decimal


class MonthOut(BaseModel):
    month: int
    margin: Decimal
    previous_margin: Decimal
    before_previous_margin: Decimal
    future: bool


class CenterOut(BaseModel):
    id: int
    name: str
    actual_margin: Decimal
    contracts_margin: Decimal
    estimate_margin: Decimal
    forecast_revenue: Decimal
    forecast_margin: Decimal
    previous_margin: Decimal | None


class ChristmasCenter(BaseModel):
    id: int
    name: str
    signed: int
    pending: int
    revenue: Decimal
    cost: Decimal
    margin: Decimal
    extra: Decimal
    invoiced_margin: Decimal
    previous_margin: Decimal | None
    forecast_margin: Decimal
    source: Literal["contratti", "fatture"]


class Christmas(BaseModel):
    season: str
    start: date
    end: date
    centers: list[ChristmasCenter]
    margin: Decimal
    forecast_margin: Decimal
    extra: Decimal
    invoiced_margin: Decimal
    previous_margin: Decimal
    signed: int
    pending: int


class ProjectionsOut(BaseModel):
    year: int
    today: date
    actual: Actual
    contracts: Amounts
    pending: Amounts
    estimate: Amounts
    forecast_revenue: Decimal
    forecast_cost: Decimal
    forecast_margin: Decimal
    fixed_costs: Decimal
    previous_fixed_costs: Decimal
    net_profit: Decimal
    previous_margin: Decimal
    previous_net_profit: Decimal
    missing_years: list[int]
    months: list[MonthOut]
    centers: list[CenterOut]
    christmas: Christmas


@router.get("/projections")
def get_projections(
    user: StaffUser, db: Db, year: Year, center: Annotated[int | None, Query(ge=1)] = None
) -> ProjectionsOut:
    """The forecast for the year, for every center or a single one."""
    return ProjectionsOut.model_validate(projections.build(db, year, center_id=center))
