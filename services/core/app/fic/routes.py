"""API of the Fatture in Cloud connection and of the imported documents (ADR-0006)."""

from collections.abc import Callable
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request, status
from fastapi.responses import RedirectResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import audit
from app.auth.dependencies import AdminUser, Db, require_role
from app.auth.models import Role, User
from app.auth.sessions import client_ip
from app.config import get_settings
from app.database import get_session_factory
from app.fic import connection
from app.fic.client import FicClient, FicError
from app.fic.models import Counterparty, Direction, Document, SyncRun
from app.fic.schemas import (
    CompanyChoice,
    ConnectResponse,
    DocumentOut,
    DocumentPage,
    FicStatus,
    SyncRequest,
    SyncRunOut,
)
from app.fic.sync import expire_stale_runs, run_in_background, start_run

router = APIRouter(tags=["fatture in cloud"])

StaffUser = Annotated[User, Depends(require_role(Role.ADMIN, Role.AMMINISTRAZIONE))]


def get_fic_client_factory() -> Callable[[], FicClient]:
    # A separate dependency so tests can replace it with a client that answers
    # with fake data, without calling FIC for real.
    return FicClient


FicFactory = Annotated[Callable[[], FicClient], Depends(get_fic_client_factory)]
SessionFactory = Annotated[Callable[[], Session], Depends(get_session_factory)]


def _bad_request(error: FicError) -> HTTPException:
    return HTTPException(status.HTTP_400_BAD_REQUEST, str(error))


@router.get("/integrations/fic")
def fic_status(user: StaffUser, db: Db) -> FicStatus:
    expire_stale_runs(db)
    conn = connection.get_connection(db)
    last = db.scalar(select(SyncRun).order_by(SyncRun.id.desc()).limit(1))
    return FicStatus(
        configured=get_settings().fic_configured,
        connected=conn is not None,
        company_id=conn.company_id if conn else None,
        company_name=conn.company_name if conn else None,
        companies=conn.companies if conn else [],
        connected_at=conn.connected_at if conn else None,
        last_sync=SyncRunOut.model_validate(last, from_attributes=True) if last else None,
    )


@router.post("/integrations/fic/connect")
def fic_connect(admin: AdminUser, db: Db) -> ConnectResponse:
    try:
        return ConnectResponse(authorization_url=connection.start(db, admin))
    except FicError as error:
        raise _bad_request(error) from None


@router.get("/integrations/fic/callback")
def fic_callback(
    request: Request,
    db: Db,
    fic_factory: FicFactory,
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
) -> RedirectResponse:
    """FIC sends the browser back here after authorisation.

    There is no session cookie (see OAuthState): the state is the
    authorisation. Either way we go back to the Integrations page with the
    outcome in the URL; error details stay in the audit log, not in the URL.
    """
    if error or not code or not state:
        return RedirectResponse("/integrazioni?fic=annullato", status.HTTP_303_SEE_OTHER)
    client = fic_factory()
    try:
        conn = connection.complete(db, client, code, state)
    except FicError as failure:
        audit.record(db, "fic_connect_failed", ip=client_ip(request), reason=str(failure))
        db.commit()
        return RedirectResponse("/integrazioni?fic=errore", status.HTTP_303_SEE_OTHER)
    finally:
        client.close()
    audit.record(
        db,
        "fic_connected",
        user=db.get(User, conn.connected_by) if conn.connected_by else None,
        ip=client_ip(request),
        company=conn.company_name,
    )
    db.commit()
    return RedirectResponse("/integrazioni?fic=collegato", status.HTTP_303_SEE_OTHER)


@router.post("/integrations/fic/company", status_code=status.HTTP_204_NO_CONTENT)
def fic_company(body: CompanyChoice, admin: AdminUser, request: Request, db: Db) -> None:
    try:
        conn = connection.select_company(db, body.company_id)
    except FicError as error:
        raise _bad_request(error) from None
    audit.record(
        db, "fic_company_selected", user=admin, ip=client_ip(request), company=conn.company_name
    )
    db.commit()


@router.post("/integrations/fic/disconnect", status_code=status.HTTP_204_NO_CONTENT)
def fic_disconnect(admin: AdminUser, request: Request, db: Db) -> None:
    connection.disconnect(db)
    audit.record(db, "fic_disconnected", user=admin, ip=client_ip(request))
    db.commit()


@router.post("/integrations/fic/sync", status_code=status.HTTP_202_ACCEPTED)
def fic_sync(
    body: SyncRequest,
    user: StaffUser,
    request: Request,
    db: Db,
    background: BackgroundTasks,
    fic_factory: FicFactory,
    session_factory: SessionFactory,
) -> SyncRunOut:
    """Start the sync and answer right away (202 = accepted, in progress). The
    result is read from GET /integrations/fic, field last_sync.
    """
    try:
        run = start_run(db, body.year, user)
    except FicError as error:
        raise HTTPException(status.HTTP_409_CONFLICT, str(error)) from None
    audit.record(db, "fic_sync_started", user=user, ip=client_ip(request), year=body.year)
    db.commit()
    background.add_task(run_in_background, run.id, session_factory, fic_factory)
    return SyncRunOut.model_validate(run, from_attributes=True)


@router.get("/documents")
def list_documents(
    user: StaffUser,
    db: Db,
    year: Annotated[int, Query(ge=2020, le=2100)],
    direction: Direction | None = None,
    search: Annotated[str | None, Query(max_length=100)] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> DocumentPage:
    filters = [func.extract("year", Document.document_date) == year]
    if direction:
        filters.append(Document.direction == direction)
    if search:
        # Search by counterparty or number. ilike = case-insensitive LIKE;
        # parameters are bound by SQLAlchemy, never concatenated into the
        # query.
        pattern = f"%{search}%"
        filters.append(Counterparty.name.ilike(pattern) | Document.number.ilike(pattern))

    base = select(Document).outerjoin(Counterparty).where(*filters)
    total_count, total_net, total_gross = db.execute(
        select(
            func.count(Document.id),
            func.coalesce(func.sum(Document.amount_net), 0),
            func.coalesce(func.sum(Document.amount_gross), 0),
        )
        .select_from(Document)
        .outerjoin(Counterparty)
        .where(*filters)
    ).one()
    documents = db.scalars(
        base.order_by(Document.document_date.desc(), Document.id.desc()).limit(limit).offset(offset)
    ).unique()

    return DocumentPage(
        documents=[
            DocumentOut(
                id=doc.id,
                direction=doc.direction.value,
                doc_type=doc.doc_type,
                number=doc.number,
                document_date=doc.document_date,
                counterparty=doc.counterparty.name if doc.counterparty else None,
                amount_net=doc.amount_net,
                amount_vat=doc.amount_vat,
                amount_gross=doc.amount_gross,
                description=doc.description,
            )
            for doc in documents
        ],
        total_count=total_count,
        total_net=total_net,
        total_gross=total_gross,
    )
