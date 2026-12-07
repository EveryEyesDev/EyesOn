from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, Field


class Company(BaseModel):
    id: int
    name: str


class SyncRunOut(BaseModel):
    year: int
    started_at: datetime
    finished_at: datetime | None
    status: str
    documents: int
    error: str | None


class FicStatus(BaseModel):
    # configured: FIC_CLIENT_ID and FIC_CLIENT_SECRET are in the .env.
    configured: bool
    connected: bool
    company_id: int | None = None
    company_name: str | None = None
    companies: list[Company] = []
    connected_at: datetime | None = None
    last_sync: SyncRunOut | None = None


class ConnectResponse(BaseModel):
    authorization_url: str


class CompanyChoice(BaseModel):
    company_id: int


class SyncRequest(BaseModel):
    # From 2020 to next year: wide enough, but it rules out a year 1900 typed
    # by mistake that would make the request spin for nothing.
    year: Annotated[int, Field(ge=2020, le=2100)]


class DocumentOut(BaseModel):
    id: int
    direction: Literal["issued", "received"]
    doc_type: str
    number: str | None
    document_date: date
    counterparty: str | None
    amount_net: Decimal
    amount_vat: Decimal
    amount_gross: Decimal
    description: str | None


class DocumentPage(BaseModel):
    documents: list[DocumentOut]
    total_count: int
    # Sums over every document matching the filter, not just the current page.
    total_net: Decimal
    total_gross: Decimal
