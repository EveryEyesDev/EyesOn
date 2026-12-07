"""Attribution rules in a file, to move them to production (ADR-0007).

The choices made by hand (this supplier always goes there, this document goes
there, these are overheads, this category means that center) live in the
database. To avoid redoing them on the server they are exported to a CSV and
loaded again after the first sync.

The keys are Fatture in Cloud ids: they are the same locally and on the server,
because the documents come from the same FIC account.

Columns (semicolon separated, like Excel CSVs with an Italian locale):
    tipo;fic_id;nome;centro
- tipo: fornitore | cliente | spesa | vendita | categoria
- nome: only for whoever reads the file (for a category it is the category)
- centro: the center name, or SPESE GENERALI (no center).
"""

import csv
from collections.abc import Iterable
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.attribution import engine
from app.attribution.imports import Report
from app.attribution.models import CategoryRule, CounterpartyRule, DocumentAssignment
from app.contracts.models import ShoppingCenter
from app.fic.models import Counterparty, Direction, Document

COLUMNS = ["tipo", "fic_id", "nome", "centro"]
# "anno" is optional: empty means every year. Older files without this column
# load as before.
ALL_COLUMNS = [*COLUMNS, "anno"]
NO_CENTER = "SPESE GENERALI"
PARTY_KINDS = {"fornitore": True, "cliente": False}
DOCUMENT_KINDS = {"spesa": Direction.RECEIVED, "vendita": Direction.ISSUED}


def rule_rows(db: Session) -> list[list[str]]:
    """The rules as tipo;fic_id;nome;centro rows, in order."""
    names = dict(db.execute(select(ShoppingCenter.id, ShoppingCenter.name)).all())

    def center(center_id: int | None) -> str:
        return names[center_id] if center_id else NO_CENTER

    rows: list[list[str]] = []
    for rule, party in db.execute(
        select(CounterpartyRule, Counterparty).join(
            Counterparty, CounterpartyRule.counterparty_id == Counterparty.id
        )
    ).all():
        kind = "fornitore" if party.is_supplier else "cliente"
        rows.append(
            [
                kind,
                str(party.fic_id or ""),
                party.name,
                center(rule.shopping_center_id),
                str(rule.year or ""),
            ]
        )
    for choice, document in db.execute(
        select(DocumentAssignment, Document).join(
            Document, DocumentAssignment.document_id == Document.id
        )
    ).all():
        kind = "spesa" if document.direction == Direction.RECEIVED else "vendita"
        who = document.counterparty.name if document.counterparty else "-"
        label = f"{who} n. {document.number or '-'} del {document.document_date:%d/%m/%Y}"
        rows.append([kind, str(document.fic_id), label, center(choice.shopping_center_id), ""])
    for rule in db.scalars(select(CategoryRule)).all():
        rows.append(["categoria", "", rule.category, center(rule.shopping_center_id), ""])
    rows.sort(key=lambda row: (row[0], row[2].lower()))
    return rows


def export_rules(db: Session, path: Path) -> int:
    rows = rule_rows(db)
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle, delimiter=";")
        writer.writerow(ALL_COLUMNS)
        writer.writerows(rows)
    return len(rows)


def import_rules(db: Session, rows: Iterable[dict[str, str]], *, recompute: bool = True) -> Report:
    report = Report()
    centers = dict(db.execute(select(ShoppingCenter.name, ShoppingCenter.id)).all())
    for row in rows:
        kind, fic_id, name, center_name = (row[c].strip() for c in COLUMNS)
        raw_year = (row.get("anno") or "").strip()
        year = int(raw_year) if raw_year.isdigit() else None
        if not kind:
            continue
        if center_name == NO_CENTER:
            center_id = None
        elif center_name in centers:
            center_id = centers[center_name]
        else:
            report.warnings.append(f"{name}: centro '{center_name}' non trovato")
            continue

        if kind in PARTY_KINDS:
            is_supplier = Counterparty.is_supplier.is_(PARTY_KINDS[kind])
            party = _by_fic_id(db, Counterparty, fic_id, is_supplier)
            if party is None and not fic_id:
                # Some contacts on FIC have no id (one-off customers and
                # suppliers): they are matched by name, like the sync does.
                party = db.scalar(
                    select(Counterparty)
                    .where(is_supplier, Counterparty.name == name)
                    .order_by(Counterparty.id)
                    .limit(1)
                )
            if party is None:
                report.warnings.append(f"{kind} '{name}' (FIC {fic_id}) non trovato")
                continue
            rule = db.scalar(
                select(CounterpartyRule).where(
                    CounterpartyRule.counterparty_id == party.id,
                    CounterpartyRule.year.is_(None)
                    if year is None
                    else CounterpartyRule.year == year,
                )
            )
            _count(report, rule)
            rule = rule or CounterpartyRule(counterparty_id=party.id, year=year)
            rule.shopping_center_id = center_id
            db.add(rule)
        elif kind in DOCUMENT_KINDS:
            document = _by_fic_id(db, Document, fic_id, Document.direction == DOCUMENT_KINDS[kind])
            if document is None:
                # The document will arrive with the sync of its year: just load
                # the file again afterwards.
                report.warnings.append(f"{kind} '{name}' (FIC {fic_id}) non ancora importata")
                continue
            choice = db.scalar(
                select(DocumentAssignment).where(DocumentAssignment.document_id == document.id)
            )
            _count(report, choice)
            choice = choice or DocumentAssignment(document_id=document.id)
            choice.shopping_center_id = center_id
            db.add(choice)
        elif kind == "categoria":
            key = engine.category_key(name)
            rule = db.scalar(select(CategoryRule).where(CategoryRule.category == key))
            _count(report, rule)
            rule = rule or CategoryRule(category=key)
            rule.shopping_center_id = center_id
            db.add(rule)
        else:
            report.warnings.append(f"tipo '{kind}' sconosciuto")
    db.flush()
    if recompute:
        engine.recompute(db)
    return report


def _by_fic_id(db: Session, model, fic_id: str, *conditions):
    if not fic_id.isdigit():
        return None
    return db.scalar(select(model).where(model.fic_id == int(fic_id), *conditions))


def _count(report: Report, existing: object | None) -> None:
    if existing is None:
        report.created += 1
    else:
        report.updated += 1
