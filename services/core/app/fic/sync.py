"""Import a year of invoices from Fatture in Cloud (ADR-0006).

Every sync reads the whole year again and updates the documents already there
(same FIC id) instead of duplicating them. With about a thousand documents a
year that is a couple of dozen requests: simpler and safer than an incremental
import, which risks missing changes.
"""

import logging
from collections.abc import Callable, Iterable
from datetime import date, timedelta
from decimal import Decimal
from itertools import batched
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.attribution import engine
from app.auth.models import User
from app.auth.security import utc_now
from app.fic import connection, einvoice
from app.fic.client import FicClient, FicError
from app.fic.models import (
    Counterparty,
    Direction,
    Document,
    DocumentLine,
    FicProforma,
    SyncRun,
)
from app.notifications import events

# Document types to import. Credit notes subtract.
ISSUED_TYPES = {"invoice": 1, "credit_note": -1}
RECEIVED_TYPES = {"expense": 1, "passive_credit_note": -1}

CENT = Decimal("0.01")
# How many documents are saved together: one FIC page.
BATCH_SIZE = 100

logger = logging.getLogger(__name__)


# A sync "running" for longer than this was interrupted (by a backend restart,
# for example) and must not block the next ones.
STALE_AFTER = timedelta(minutes=30)


def start_run(db: Session, year: int, user: User | None) -> SyncRun:
    """Record a new sync, unless one is already running."""
    expire_stale_runs(db)
    if db.scalar(select(SyncRun).where(SyncRun.status == "running")) is not None:
        raise FicError("C'è già una sincronizzazione in corso: attendi che finisca")
    run = SyncRun(year=year, started_by=user.id if user else None)
    db.add(run)
    db.commit()
    return run


def missing_years(db: Session, years: set[int], today: date | None = None) -> list[int]:
    """The years, among the requested ones, that were never imported
    successfully from FIC. Future years do not count: there is nothing to
    import. Pages use this to warn that a comparison with a year never imported
    means nothing.
    """
    this_year = (today or date.today()).year
    imported = set(db.scalars(select(SyncRun.year).where(SyncRun.status == "ok")).all())
    return sorted(year for year in years if year <= this_year and year not in imported)


def expire_stale_runs(db: Session) -> None:
    _close(db, SyncRun.started_at < utc_now() - STALE_AFTER)


def close_interrupted_runs(db: Session) -> int:
    """At backend start-up: a sync still "running" was interrupted by the
    restart, because there is a single backend and the old one is already gone.
    It is closed right away, without waiting 30 minutes.
    """
    return _close(db)


def is_running(db: Session) -> bool:
    """Is there a live sync (not stuck for more than 30 minutes)?"""
    query = select(SyncRun.id).where(
        SyncRun.status == "running", SyncRun.started_at >= utc_now() - STALE_AFTER
    )
    return db.scalar(query.limit(1)) is not None


def _close(db: Session, *conditions: Any) -> int:
    stale = db.scalars(select(SyncRun).where(SyncRun.status == "running", *conditions)).all()
    for run in stale:
        run.status = "error"
        run.error = "Interrotta: il backend si è fermato durante la sincronizzazione"
        run.finished_at = utc_now()
    if stale:
        db.commit()
    return len(stale)


def run_in_background(
    run_id: int,
    session_factory: Callable[[], Session],
    client_factory: Callable[[], FicClient],
) -> None:
    """Run the sync after the request has already been answered.

    A whole year takes tens of seconds: too long to keep the browser request
    open, which Next.js drops after about 30 seconds ("socket hang up"). The
    browser gets "in progress" right away and then polls the status until the
    sync is done.
    """
    client = client_factory()
    try:
        with session_factory() as db:
            run = db.get(SyncRun, run_id)
            if run is not None:
                execute(db, client, run)
    finally:
        client.close()


def execute(db: Session, client: FicClient, run: SyncRun) -> SyncRun:
    try:
        token, company_id = connection.access_token(db, client)
        parties = _Parties(db)
        count = 0
        for doc_type, sign in ISSUED_TYPES.items():
            raws = client.issued_documents(token, company_id, doc_type, run.year)
            count += _import(db, parties, raws, Direction.ISSUED, doc_type, sign)
        for doc_type, sign in RECEIVED_TYPES.items():
            raws = client.received_documents(token, company_id, doc_type, run.year)
            count += _import(db, parties, raws, Direction.RECEIVED, doc_type, sign)
        # FIC proformas, including the ones not created in the app: they are
        # needed for receivables (ADR-0009), not for margins.
        _import_proformas(
            db, parties, client.issued_documents(token, company_id, "proforma", run.year)
        )
        run.documents = count
        # New or changed lines are attributed to centers again.
        engine.recompute(db, run.year)
        # Expenses still without a center: look into the e-invoice XML, which
        # sometimes names the center, and attribute again.
        if einvoice.enrich(db, client, token, company_id, run.year):
            engine.recompute(db, run.year)
        run.status = "ok"
    except Exception as error:
        # All of the year or nothing: the rollback also undoes the documents of
        # this run already processed, so no half-written data is left. Those of
        # previous syncs stay as they were. Any error, even an unexpected one,
        # closes the sync: it must not stay "running" forever.
        db.rollback()
        run.status = "error"
        if isinstance(error, FicError):
            run.error = str(error)
        else:
            logger.exception("FIC sync failed")
            run.error = "Errore inatteso durante l'importazione: i dettagli sono nel log del server"
    run.finished_at = utc_now()
    db.commit()
    # Notify whoever started it: a year can take minutes and the page may be
    # closed in the meantime.
    starter = db.get(User, run.started_by) if run.started_by else None
    events.import_finished(db, starter, run.year, run.status == "ok", run.documents or 0)
    return run


def _import(
    db: Session,
    parties: "_Parties",
    raws: Iterable[dict[str, Any]],
    direction: Direction,
    doc_type: str,
    sign: int,
) -> int:
    """Save the documents one batch at a time (ADR-0006).

    The database is far from the server (managed Postgres in another network):
    every round trip costs a few hundredths of a second. Instead of looking up
    document and counterparty one by one, each batch of 100 documents takes two
    queries and a single flush.
    """
    count = 0
    for batch in batched(raws, BATCH_SIZE, strict=False):
        # No autoflush halfway through a batch: everything is saved at the end,
        # when each document already has its amounts.
        with db.no_autoflush:
            parties.preload(batch, direction)
            known = _existing_documents(db, direction, [raw["id"] for raw in batch])
            for raw in batch:
                document = known.get(raw["id"])
                if document is None:
                    document = Document(fic_id=raw["id"], direction=direction)
                    known[raw["id"]] = document
                    db.add(document)
                _fill(document, raw, parties.get(raw.get("entity"), direction), doc_type, sign)
        db.flush()
        count += len(batch)
    return count


def _existing_documents(
    db: Session, direction: Direction, fic_ids: list[int]
) -> dict[int, Document]:
    # Lines are loaded right away, in a single query: we need them to replace
    # them.
    documents = db.scalars(
        select(Document)
        .where(Document.direction == direction, Document.fic_id.in_(fic_ids))
        .options(selectinload(Document.lines))
    ).all()
    return {document.fic_id: document for document in documents}


def _fill(
    document: Document,
    raw: dict[str, Any],
    counterparty: Counterparty | None,
    doc_type: str,
    sign: int,
) -> None:
    document.doc_type = doc_type
    document.number = _number(raw)
    document.document_date = date.fromisoformat(raw["date"])
    document.counterparty = counterparty
    document.amount_net = _money(raw.get("amount_net")) * sign
    document.amount_vat = _money(raw.get("amount_vat")) * sign
    document.amount_gross = _money(raw.get("amount_gross")) * sign
    document.description = raw.get("subject") or raw.get("description") or None
    document.category = (raw.get("category") or "").strip() or None
    document.einvoice = bool(raw.get("e_invoice"))
    document.due_date, document.fic_paid = _payments(raw)
    original = raw.get("original_document") or {}
    document.original_proforma_fic_id = (
        original.get("id") if original.get("type") == "proforma" else None
    )
    # All lines are replaced: simpler than comparing them one by one, and the
    # old ones are deleted on their own (delete-orphan).
    document.lines = [
        _line(position, item, sign) for position, item in enumerate(raw.get("items_list") or [])
    ]


def _import_proformas(db: Session, parties: "_Parties", raws: Iterable[dict[str, Any]]) -> None:
    """Save the year's FIC proformas, in batches like the documents."""
    for batch in batched(raws, BATCH_SIZE, strict=False):
        with db.no_autoflush:
            parties.preload(batch, Direction.ISSUED)
            ids = [raw["id"] for raw in batch]
            known = {
                p.fic_id: p
                for p in db.scalars(select(FicProforma).where(FicProforma.fic_id.in_(ids)))
            }
            for raw in batch:
                proforma = known.get(raw["id"])
                if proforma is None:
                    proforma = known[raw["id"]] = FicProforma(fic_id=raw["id"])
                    db.add(proforma)
                proforma.number = _number(raw)
                proforma.document_date = date.fromisoformat(raw["date"])
                proforma.counterparty = parties.get(raw.get("entity"), Direction.ISSUED)
                proforma.description = raw.get("subject") or raw.get("description") or None
                proforma.amount_gross = _money(raw.get("amount_gross"))
                proforma.due_date, proforma.fic_paid = _payments(raw)
        db.flush()


def _payments(raw: dict[str, Any]) -> tuple[date | None, Decimal]:
    """From the FIC installments: the next unpaid due date (or the last one, if
    all are paid) and how much is already paid. Reversed installments do not
    count.
    """
    rates = [p for p in raw.get("payments_list") or [] if p.get("status") != "reversed"]
    paid = sum((_money(p.get("amount")) for p in rates if p.get("status") == "paid"), CENT * 0)
    dates = sorted(
        (date.fromisoformat(p["due_date"]), p.get("status") == "paid")
        for p in rates
        if p.get("due_date")
    )
    unpaid = [day for day, done in dates if not done]
    due = unpaid[0] if unpaid else (dates[-1][0] if dates else None)
    return due, paid


class _Parties:
    """Customers and suppliers already seen during this sync.

    The same operator shows up in dozens of invoices: we look them up once and
    reuse them. Keys are the FIC id or, for one-off customers with no id on
    FIC, the name.
    """

    def __init__(self, db: Session) -> None:
        self.db = db
        self.known: dict[tuple[bool, str, Any], Counterparty] = {}

    @staticmethod
    def _key(entity: dict[str, Any], is_supplier: bool) -> tuple[bool, str, Any]:
        if entity.get("id"):
            return (is_supplier, "id", entity["id"])
        return (is_supplier, "name", _name(entity))

    def preload(self, raws: Iterable[dict[str, Any]], direction: Direction) -> None:
        is_supplier = direction == Direction.RECEIVED
        keys = {self._key(raw["entity"], is_supplier) for raw in raws if raw.get("entity")}
        missing = keys - self.known.keys()
        ids = [value for _, kind, value in missing if kind == "id"]
        names = [value for _, kind, value in missing if kind == "name"]
        query = select(Counterparty).where(Counterparty.is_supplier == is_supplier)
        if ids:
            for party in self.db.scalars(query.where(Counterparty.fic_id.in_(ids))):
                self.known[(is_supplier, "id", party.fic_id)] = party
        if names:
            for party in self.db.scalars(
                query.where(Counterparty.name.in_(names)).order_by(Counterparty.id)
            ):
                # Two contacts with the same name: the first one wins, as
                # before.
                self.known.setdefault((is_supplier, "name", party.name), party)

    def get(self, entity: dict[str, Any] | None, direction: Direction) -> Counterparty | None:
        if not entity:
            return None
        is_supplier = direction == Direction.RECEIVED
        key = self._key(entity, is_supplier)
        party = self.known.get(key)
        if party is None:
            party = Counterparty(fic_id=entity.get("id"), is_supplier=is_supplier)
            self.db.add(party)
            self.known[key] = party
        party.name = _name(entity)
        party.vat_number = entity.get("vat_number") or None
        party.tax_code = entity.get("tax_code") or None
        email = (entity.get("email") or entity.get("certified_email") or "").strip()
        party.email = email[:254] or None
        return party


def _name(entity: dict[str, Any]) -> str:
    return (entity.get("name") or "Senza nome").strip()


def _line(position: int, item: dict[str, Any], sign: int) -> DocumentLine:
    quantity = Decimal(str(item.get("qty") or 1))
    discount = Decimal(str(item.get("discount") or 0))
    net = _money(item.get("net_price")) * quantity * (1 - discount / 100) * sign
    name = (item.get("name") or "").strip()
    extra = (item.get("description") or "").strip()
    vat = item.get("vat") or {}
    return DocumentLine(
        position=position,
        description=f"{name} {extra}".strip() if extra and extra != name else name,
        quantity=quantity,
        net_amount=net.quantize(CENT),
        vat_rate=Decimal(str(vat["value"])) if vat.get("value") is not None else None,
    )


def _number(raw: dict[str, Any]) -> str | None:
    # Issued invoices: number + numbering (e.g. "12" + "/A"). Expenses: the
    # supplier's invoice number.
    if raw.get("number") is not None:
        return f"{raw['number']}{raw.get('numeration') or ''}"
    return raw.get("invoice_number")


def _money(value: Any) -> Decimal:
    # str() before Decimal: Decimal(0.1) would give 0.1000000000000000055...
    return Decimal(str(value or 0)).quantize(CENT)
