from typing import Annotated

from fastapi import APIRouter, Depends, Response, status

from app.database import database_is_reachable

router = APIRouter(tags=["servizio"])


@router.get("/health")
def health(
    response: Response,
    database_ok: Annotated[bool, Depends(database_is_reachable)],
) -> dict[str, str]:
    """Whether the backend is able to work.

    Used by deploys (to know whether the new version started) and by Next.js.
    We answer 503 if the database does not respond: without a database the
    backend cannot do anything useful, so it must not look "healthy".
    """
    if not database_ok:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return {"status": "unavailable", "database": "unreachable"}
    return {"status": "ok", "database": "ok"}


@router.get("/health/live")
def live() -> dict[str, str]:
    """Only says that the process is up and answering, without touching the
    database.

    Docker's health check on the server calls it every 30 seconds (ADR-0016):
    if it queried the database, a serverless Postgres would never scale to zero
    and would burn through its compute hours. The database is still checked at
    every start, because migrations run before the server: if the database does
    not answer, the container never gets this far.
    """
    return {"status": "ok"}
