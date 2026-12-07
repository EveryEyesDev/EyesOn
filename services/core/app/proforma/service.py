"""Generating proformas, issuing them on FIC and their statuses (ADR-0024)."""

from datetime import date, timedelta
from decimal import Decimal
from typing import Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.security import utc_now
from app.contracts.calc import contract_totals, period_amounts
from app.contracts.models import Contract, ContractStatus
from app.contracts.pdf import italian_date, placeholder_values, render_text
from app.fic import connection
from app.fic.client import FicClient, FicError
from app.proforma.models import Proforma, ProformaSettings, ProformaStatus

CENT = Decimal("0.01")

# Allowed status transitions: from which status you can go to which.
TRANSITIONS: dict[ProformaStatus, set[ProformaStatus]] = {
    ProformaStatus.BOZZA: {ProformaStatus.ANNULLATO},
    ProformaStatus.EMESSO: {
        ProformaStatus.PAGATO,
        ProformaStatus.FATTURATO,
        ProformaStatus.ANNULLATO,
    },
    ProformaStatus.PAGATO: {ProformaStatus.FATTURATO, ProformaStatus.EMESSO},
    ProformaStatus.FATTURATO: set(),
    ProformaStatus.ANNULLATO: set(),
}


class ProformaError(Exception):
    """Operation not allowed, with a message for the user."""


def get_settings(db: Session) -> ProformaSettings:
    settings = db.scalar(select(ProformaSettings))
    if settings is None:
        settings = ProformaSettings()
        db.add(settings)
        db.flush()
    return settings


def generate(
    db: Session, contract: Contract, split: Literal["unico", "per_periodo"], today: date
) -> list[Proforma]:
    """Draft proformas from the contract: one for the whole contract or one per period."""
    if contract.status == ContractStatus.ANNULLATO:
        raise ProformaError("Il contratto è annullato")
    settings = get_settings(db)
    values = placeholder_values(contract, today)

    if split == "unico":
        period_text = (
            f"dal {italian_date(contract.start_date)} al {italian_date(contract.end_date)}"
        )
        items = [(period_text, contract_totals(contract).sale)]
    else:
        items = [(period.label, period_amounts(period)[1]) for period in contract.periods]

    proformas = []
    for period_text, net in items:
        net = net.quantize(CENT)
        description = render_text(settings.line_template, {**values, "periodo": period_text})
        proforma = Proforma(
            contract=contract,
            description=description,
            issue_date=today,
            due_date=today + timedelta(days=settings.payment_days),
            amount_net=net,
            vat_rate=settings.vat_rate,
            amount_gross=(net * (1 + settings.vat_rate / 100)).quantize(CENT),
        )
        db.add(proforma)
        proformas.append(proforma)
    db.flush()
    return proformas


MISSING_CLIENT = (
    "Collega al contratto il cliente di Fatture in Cloud prima di emettere: "
    "si sceglie nel riquadro del contratto o nell'anteprima del proforma"
)


def is_demo(proforma: Proforma) -> bool:
    """Proforma of a demo contract (ADR-0013): it never goes to Fatture in Cloud."""
    from app import demo  # here and not at the top: demo uses this module

    return proforma.contract.notes == demo.MARK


def fic_document(db: Session, proforma: Proforma) -> dict:
    """The document exactly as it is sent to Fatture in Cloud: used by issuing
    and by the preview, so what you see is what goes out.
    """
    customer = proforma.contract.client
    settings = get_settings(db)
    return {
        "type": "proforma",
        "entity": {"id": customer.fic_id if customer else None},
        "date": proforma.issue_date.isoformat(),
        "items_list": [
            {
                "name": proforma.description[:500],
                "qty": 1,
                # JSON numbers: FIC does not accept amounts as text. With two
                # decimals the conversion is exact.
                "net_price": float(proforma.amount_net),
                "vat": {"id": settings.fic_vat_id},
            }
        ],
        "payments_list": [
            {
                "amount": float(proforma.amount_gross),
                "due_date": proforma.due_date.isoformat(),
                "status": "not_paid",
            }
        ],
        "notes": settings.notes,
    }


def emit(db: Session, client: FicClient, proforma: Proforma) -> Proforma:
    """Create the proforma on Fatture in Cloud. Never an invoice: the type is
    fixed to "proforma" here, and the client refuses any other type anyway.

    A demo proforma does not call Fatture in Cloud: it gets a "DEMO-n" number
    like the ones of demo-load and is removed by demo-remove.
    """
    if proforma.status != ProformaStatus.BOZZA:
        raise ProformaError("Solo un proforma in bozza si può emettere")
    if is_demo(proforma):
        proforma.fic_number = f"DEMO-{proforma.id}"
        proforma.status = ProformaStatus.EMESSO
        proforma.issued_at = utc_now()
        db.flush()
        return proforma
    customer = proforma.contract.client
    if customer is None or customer.fic_id is None:
        raise ProformaError(MISSING_CLIENT)

    document = fic_document(db, proforma)
    token, company_id = connection.access_token(db, client)
    created = client.create_proforma(token, company_id, document)
    proforma.fic_id = created["id"]
    proforma.fic_number = str(created.get("number") or "") or None
    proforma.status = ProformaStatus.EMESSO
    proforma.issued_at = utc_now()
    db.flush()
    return proforma


def change_status(proforma: Proforma, new: ProformaStatus, paid_on: date | None) -> None:
    if new not in TRANSITIONS[proforma.status]:
        raise ProformaError(f"Un proforma {proforma.status.value} non può diventare {new.value}")
    proforma.status = new
    if new == ProformaStatus.PAGATO:
        proforma.paid_on = paid_on or date.today()
    elif new == ProformaStatus.EMESSO:
        # Payment marked by mistake: back to "emesso".
        proforma.paid_on = None


__all__ = [
    "FicError",
    "ProformaError",
    "change_status",
    "emit",
    "fic_document",
    "generate",
    "get_settings",
    "is_demo",
]
