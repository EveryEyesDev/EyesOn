"""Messages of the notifications that go out immediately (ADR-0012).

Whoever does the thing (signature, payment, import, login) calls one of these
functions AFTER saving: if the push service does not answer, what happened is
saved anyway (see service.notify).
"""

from collections.abc import Sequence
from decimal import Decimal
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from app.auth.models import User
from app.auth.security import utc_now
from app.contracts.models import Contract
from app.notifications.service import Message, notify
from app.proforma.models import Proforma

ROME = ZoneInfo("Europe/Rome")


def contract_signed(db: Session, contract: Contract, signed: bool) -> None:
    where = f"{contract.operator_name} ({contract.shopping_center.name})"
    message = (
        Message(
            "Contratto firmato", f"{where} ha firmato il contratto.", f"/contratti/{contract.id}"
        )
        if signed
        else Message(
            "Firma non completata",
            f"{where}: la richiesta di firma è stata rifiutata o è scaduta.",
            f"/contratti/{contract.id}",
        )
    )
    notify(db, "contratto_firmato", message)


def proformas_paid(db: Session, paid: Sequence[Proforma], actor: User | None) -> None:
    if not paid:
        return
    if len(paid) == 1:
        body = f"{paid[0].contract.operator_name}: {_euro(paid[0].amount_gross)} incassati."
    else:
        total = sum((p.amount_gross for p in paid), Decimal(0))
        body = f"{len(paid)} proforma pagati, in tutto {_euro(total)}."
    title = "Proforma pagato" if len(paid) == 1 else "Proforma pagati"
    notify(db, "proforma_pagato", Message(title, body, "/proforma"), exclude=actor)


def import_finished(db: Session, user: User | None, year: int, ok: bool, documents: int) -> None:
    if user is None:
        return
    message = (
        Message(
            "Importazione finita",
            f"Fatture del {year} importate da Fatture in Cloud: {documents} documenti.",
            "/fatturazione",
        )
        if ok
        else Message(
            "Importazione non riuscita",
            f"L'importazione del {year} da Fatture in Cloud si è fermata: riprova.",
            "/fatturazione",
        )
    )
    notify(db, "importazione_fic", message, [user])


def new_login(db: Session, user: User, device: str) -> None:
    when = utc_now().astimezone(ROME).strftime("%H:%M")
    message = Message(
        "Nuovo accesso",
        f"{device} è entrato con il tuo utente alle {when}. Se non sei tu, cambia la password "
        "e scollegalo da Dispositivi.",
        "/dispositivi",
    )
    notify(db, "nuovo_accesso", message, [user])


def _euro(amount: Decimal) -> str:
    text = f"{amount:,.2f}".replace(",", " ").replace(".", ",").replace(" ", ".")
    return f"{text} €"
