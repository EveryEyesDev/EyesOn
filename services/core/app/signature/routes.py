"""E-signature API and YouSign webhook (ADR-0010)."""

import json
import re
from collections.abc import Callable
from datetime import date, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app import audit
from app.auth.dependencies import Db, require_role
from app.auth.models import Role, User
from app.auth.schemas import Email
from app.auth.security import utc_now
from app.auth.sessions import client_ip
from app.config import get_settings
from app.contracts.models import Contract, ContractStatus, ContractTemplate
from app.contracts.pdf import contract_pdf
from app.notifications import events
from app.signature.models import ContractSignature, SignatureStatus
from app.signature.yousign import YousignClient, YousignError, verify_webhook

router = APIRouter(tags=["firma elettronica"])

StaffUser = Annotated[User, Depends(require_role(Role.ADMIN, Role.AMMINISTRAZIONE))]

# YouSign events that close a request, and the status that follows.
FINAL_EVENTS = {
    "signature_request.done": SignatureStatus.FIRMATA,
    "signature_request.declined": SignatureStatus.RIFIUTATA,
    "signature_request.expired": SignatureStatus.SCADUTA,
    "signature_request.canceled": SignatureStatus.ANNULLATA,
}

# YouSign events are small JSON payloads: a few KB.
MAX_WEBHOOK_BYTES = 64 * 1024


def get_yousign_factory() -> Callable[[], YousignClient]:
    # Separate dependency: tests replace it with a fake YouSign.
    settings = get_settings()

    def factory() -> YousignClient:
        key = settings.yousign_api_key.get_secret_value() if settings.yousign_api_key else ""
        return YousignClient(key, settings.yousign_sandbox)

    return factory


YousignFactory = Annotated[Callable[[], YousignClient], Depends(get_yousign_factory)]


class SendRequest(BaseModel):
    signer_first_name: Annotated[str, Field(min_length=1, max_length=100)]
    signer_last_name: Annotated[str, Field(min_length=1, max_length=100)]
    # If missing, the contract email is used.
    signer_email: Email | None = None


class SignatureOut(BaseModel):
    status: SignatureStatus
    signer_email: str
    sent_at: datetime
    completed_at: datetime | None
    has_signed_pdf: bool


class YousignStatus(BaseModel):
    configured: bool
    sandbox: bool


def _latest(db: Db, contract_id: int) -> ContractSignature | None:
    return db.scalar(
        select(ContractSignature)
        .where(ContractSignature.contract_id == contract_id)
        .order_by(ContractSignature.id.desc())
        .limit(1)
    )


def _contract(db: Db, contract_id: int) -> Contract:
    contract = db.get(Contract, contract_id)
    if contract is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Contratto non trovato")
    return contract


def _out(signature: ContractSignature) -> SignatureOut:
    return SignatureOut(
        status=signature.status,
        signer_email=signature.signer_email,
        sent_at=signature.sent_at,
        completed_at=signature.completed_at,
        # Check for presence without loading the PDF (deferred column).
        has_signed_pdf=signature.status == SignatureStatus.FIRMATA,
    )


def page_count(pdf: bytes) -> int:
    # Every page of a PDF is a "/Type /Page" object ("/Pages" is the index).
    return max(1, len(re.findall(rb"/Type\s*/Page(?!s)", pdf)))


@router.get("/integrations/yousign")
def yousign_status(user: StaffUser) -> YousignStatus:
    settings = get_settings()
    return YousignStatus(configured=settings.yousign_configured, sandbox=settings.yousign_sandbox)


@router.post("/contracts/{contract_id}/signature", status_code=status.HTTP_201_CREATED)
def send(
    contract_id: int,
    body: SendRequest,
    user: StaffUser,
    request: Request,
    db: Db,
    factory: YousignFactory,
) -> SignatureOut:
    if not get_settings().yousign_configured:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "YouSign non è configurato: mancano YOUSIGN_API_KEY e YOUSIGN_WEBHOOK_SECRET",
        )
    contract = _contract(db, contract_id)
    if contract.status != ContractStatus.BOZZA:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Si invia alla firma solo un contratto in bozza"
        )
    email = body.signer_email or contract.operator_email
    if not email:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Manca l'email di chi firma")
    template = contract.template or db.scalar(
        select(ContractTemplate).order_by(ContractTemplate.id)
    )
    if template is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Nessun modello di contratto disponibile")

    pdf = contract_pdf(contract, template.body, date.today())
    client = factory()
    try:
        request_id = client.send_for_signature(
            name=f"Contratto {contract.operator_name} - {contract.shopping_center.name}",
            pdf=pdf,
            filename=f"contratto-{contract.id}.pdf",
            signer={
                "first_name": body.signer_first_name,
                "last_name": body.signer_last_name,
                "email": email,
            },
            page=page_count(pdf),
        )
    except YousignError as error:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(error)) from None
    finally:
        client.close()

    signature = ContractSignature(
        contract_id=contract.id, yousign_request_id=request_id, signer_email=email
    )
    db.add(signature)
    # From here on the contract cannot be edited: the text sent is the one that
    # counts.
    contract.status = ContractStatus.DA_FIRMARE
    audit.record(
        db, "signature_sent", user=user, ip=client_ip(request), contract=contract.id, signer=email
    )
    db.commit()
    return _out(signature)


@router.get("/contracts/{contract_id}/signature")
def get_signature(contract_id: int, user: StaffUser, db: Db) -> SignatureOut | None:
    signature = _latest(db, contract_id)
    return _out(signature) if signature else None


@router.post("/contracts/{contract_id}/signature/cancel")
def cancel(
    contract_id: int, user: StaffUser, request: Request, db: Db, factory: YousignFactory
) -> SignatureOut:
    contract = _contract(db, contract_id)
    signature = _latest(db, contract_id)
    if signature is None or signature.status != SignatureStatus.INVIATA:
        raise HTTPException(status.HTTP_409_CONFLICT, "Nessuna firma in corso da annullare")
    client = factory()
    try:
        client.cancel(signature.yousign_request_id)
    except YousignError as error:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(error)) from None
    finally:
        client.close()
    signature.status = SignatureStatus.ANNULLATA
    signature.completed_at = utc_now()
    contract.status = ContractStatus.BOZZA
    audit.record(db, "signature_canceled", user=user, ip=client_ip(request), contract=contract.id)
    db.commit()
    return _out(signature)


@router.get("/contracts/{contract_id}/signed-pdf")
def signed_pdf(contract_id: int, user: StaffUser, db: Db) -> Response:
    signature = _latest(db, contract_id)
    if signature is None or signature.signed_pdf is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Nessun contratto firmato disponibile")
    return Response(
        signature.signed_pdf,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="contratto-{contract_id}-firmato.pdf"'
        },
    )


@router.post("/webhooks/yousign")
async def yousign_webhook(request: Request, db: Db, factory: YousignFactory) -> dict[str, str]:
    """YouSign calls this when a request changes status.

    No session and no Origin header (it is a server, not a browser): the only
    proof that the call comes from YouSign is the HMAC signature. It is checked
    BEFORE reading the content; without a valid signature: 401.

    It is async only to read the raw body in chunks. The rest (database and
    download of the signed PDF, up to 30 seconds) are blocking calls: inside an
    async function they would stall the whole server, so they run in a separate
    thread, like normal routes.
    """
    # Public endpoint: read at most MAX_WEBHOOK_BYTES, then stop.
    body = b""
    async for chunk in request.stream():
        body += chunk
        if len(body) > MAX_WEBHOOK_BYTES:
            raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, "Evento troppo grande")
    return await run_in_threadpool(
        handle_event, db, factory, body, request.headers.get("x-yousign-signature-256")
    )


def handle_event(
    db: Session, factory: Callable[[], YousignClient], body: bytes, signature_header: str | None
) -> dict[str, str]:
    secret = get_settings().yousign_webhook_secret
    if not verify_webhook(body, signature_header, secret.get_secret_value() if secret else ""):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Firma del webhook non valida")

    try:
        event = json.loads(body)
        event_name = event["event_name"]
        request_id = event["data"]["signature_request"]["id"]
    except (ValueError, KeyError, TypeError):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Evento non riconosciuto") from None

    new_status = FINAL_EVENTS.get(event_name)
    signature = db.scalar(
        select(ContractSignature).where(ContractSignature.yousign_request_id == request_id)
    )
    # Intermediate events or requests that are not ours: answer 200 and nothing
    # else, otherwise YouSign would keep retrying.
    if new_status is None or signature is None or signature.status != SignatureStatus.INVIATA:
        return {"result": "ignorato"}

    contract = db.get(Contract, signature.contract_id)
    signature.status = new_status
    signature.completed_at = utc_now()
    if new_status == SignatureStatus.FIRMATA:
        client = factory()
        try:
            signature.signed_pdf = client.download_signed(request_id)
        except YousignError:
            # The PDF can be downloaded again later; the "firmato" status holds
            # anyway.
            signature.signed_pdf = None
        finally:
            client.close()
        if contract:
            contract.status = ContractStatus.FIRMATO
    elif contract:
        contract.status = ContractStatus.BOZZA
    audit.record(db, "signature_" + new_status.value, contract=signature.contract_id, via="yousign")
    db.commit()
    if contract:
        events.contract_signed(db, contract, signed=new_status == SignatureStatus.FIRMATA)
    return {"result": "ok"}
