"""Load centers, sectors and operator sectors from a CSV file (ADR-0007).

Meant for the first setup, so nobody has to type dozens of centers with their
keywords: after that they are edited from the app. A center or sector with the
same name is updated, not duplicated; an operator that already had a sector
takes the one in the file.

The CSV uses semicolons, like the ones Excel saves with an Italian locale.
"""

import csv
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.attribution import engine
from app.attribution.models import CounterpartyRule, CounterpartySector, Sector
from app.contracts.models import ShoppingCenter
from app.fic.models import Counterparty

CENTER_COLUMNS = {"nome", "citta", "parole_chiave", "fornitore"}
SECTOR_COLUMNS = {"nome", "parole_chiave"}
OPERATOR_COLUMNS = {"operatore", "merceologia"}


class InvalidFile(ValueError):
    """A file that cannot be loaded: the message says why."""


@dataclass
class Report:
    created: int = 0
    updated: int = 0
    warnings: list[str] = field(default_factory=list)


def read_rows(path: Path, columns: set[str]) -> list[dict[str, str]]:
    # utf-8-sig: Excel puts an invisible character (BOM) at the start.
    with path.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle, delimiter=";")
        missing = columns - set(reader.fieldnames or [])
        if missing:
            raise InvalidFile(f"Mancano le colonne: {', '.join(sorted(missing))}")
        return [{k: (v or "").strip() for k, v in row.items() if k} for row in reader]


def clean_keywords(value: str) -> str:
    words = [w.strip().lower() for w in value.split("|")]
    return "|".join(dict.fromkeys(w for w in words if w))


def clean_names(value: str) -> list[str]:
    return [n.strip() for n in value.split("|") if n.strip()]


def import_centers(
    db: Session, rows: Iterable[dict[str, str]], *, recompute: bool = True
) -> Report:
    report = Report()
    for row in rows:
        name = row["nome"]
        if not name:
            continue
        center = db.scalar(select(ShoppingCenter).where(ShoppingCenter.name == name))
        if center is None:
            center = ShoppingCenter(name=name)
            db.add(center)
            report.created += 1
        else:
            report.updated += 1
        center.city = row.get("citta") or None
        # Optional column: only the configuration export writes it.
        if row.get("attivo"):
            center.is_active = row["attivo"] != "no"
        center.keywords = clean_keywords(row["parole_chiave"])
        db.flush()
        # Several suppliers separated by "|": the same center can appear on FIC
        # with two contacts. The first becomes the center's supplier, the
        # others an "always this center" rule, like a remembered assignment.
        suppliers = []
        for supplier_name in clean_names(row.get("fornitore", "")):
            supplier = db.scalar(
                select(Counterparty).where(
                    Counterparty.is_supplier.is_(True), Counterparty.name == supplier_name
                )
            )
            if supplier is None:
                report.warnings.append(f"{name}: fornitore '{supplier_name}' non trovato")
            else:
                suppliers.append(supplier)
        center.supplier_id = suppliers[0].id if suppliers else None
        for supplier in suppliers[1:]:
            rule = db.scalar(
                select(CounterpartyRule).where(
                    CounterpartyRule.counterparty_id == supplier.id,
                    CounterpartyRule.year.is_(None),
                )
            ) or CounterpartyRule(counterparty_id=supplier.id)
            rule.shopping_center_id = center.id
            db.add(rule)
    db.flush()
    if recompute:
        engine.recompute(db)
    return report


def import_sectors(
    db: Session, rows: Iterable[dict[str, str]], *, recompute: bool = True
) -> Report:
    report = Report()
    for row in rows:
        name = row["nome"]
        if not name:
            continue
        sector = db.scalar(select(Sector).where(Sector.name == name))
        if sector is None:
            sector = Sector(name=name)
            db.add(sector)
            report.created += 1
        else:
            report.updated += 1
        sector.keywords = clean_keywords(row["parole_chiave"])
    db.flush()
    if recompute:
        engine.recompute(db)
    return report


def import_operator_sectors(
    db: Session, rows: Iterable[dict[str, str]], *, recompute: bool = True
) -> Report:
    """The sector of each operator, like the choice on the Sectors page.
    Operator and sector must already exist: a name that is not found ends up in
    the warnings and the row is skipped.

    On FIC the same operator can have two contacts with the same name: the
    sector goes to both.
    """
    report = Report()
    for row in rows:
        name, sector_name = row["operatore"], row["merceologia"]
        if not name or not sector_name:
            continue
        parties = db.scalars(
            select(Counterparty).where(
                Counterparty.is_supplier.is_(False), Counterparty.name == name
            )
        ).all()
        sector = db.scalar(select(Sector).where(Sector.name == sector_name))
        if not parties:
            report.warnings.append(f"operatore '{name}' non trovato")
            continue
        if sector is None:
            report.warnings.append(f"{name}: merceologia '{sector_name}' non trovata")
            continue
        for party in parties:
            chosen = db.scalar(
                select(CounterpartySector).where(CounterpartySector.counterparty_id == party.id)
            )
            if chosen is None:
                db.add(CounterpartySector(counterparty_id=party.id, sector_id=sector.id))
                report.created += 1
            else:
                chosen.sector_id = sector.id
                report.updated += 1
    db.flush()
    if recompute:
        engine.recompute(db)
    return report
