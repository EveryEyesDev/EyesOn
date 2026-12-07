"""The attribution configuration in a single file, to move it from one database
to another (ADR-0007). Think of it as a seeder for what was prepared locally:

- centers with city, keywords, supplier and active flag;
- sectors with their keywords;
- the sector chosen for each operator;
- the manual rules (suppliers, documents, overheads, FIC categories).

The file contains customer and supplier names, so it never goes into git.

Load it after importing the invoices: suppliers, operators and documents are
looked up by name or FIC id, so they must already exist. Loading it twice does
not duplicate anything, it updates. At the end the attribution of every year is
recomputed once.
"""

import json
import sys
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.attribution import engine, imports, rules_io
from app.attribution.models import CounterpartySector, Sector
from app.contracts.models import ShoppingCenter
from app.fic.models import Counterparty

VERSION = 1
# A real file is a few tens of KB: anything bigger is not one of ours.
MAX_BYTES = 5 * 1024 * 1024


def _text() -> Any:
    # Keywords and supplier names, separated by "|".
    return Field(default="", max_length=4000)


class _Row(BaseModel):
    # extra="forbid": an unknown column means the wrong file.
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class CenterRow(_Row):
    nome: str = Field(min_length=1, max_length=120)
    citta: str = Field(default="", max_length=120)
    parole_chiave: str = _text()
    fornitore: str = _text()
    # The supplier's FIC id: the name on FIC can change, the id cannot.
    fornitore_fic_id: str = Field(default="", max_length=20, pattern=r"^\d*$")
    attivo: str = Field(default="si", pattern="^(si|no)$")


class SectorRow(_Row):
    nome: str = Field(min_length=1, max_length=80)
    parole_chiave: str = _text()


class OperatorRow(_Row):
    operatore: str = Field(min_length=1, max_length=255)
    merceologia: str = Field(min_length=1, max_length=80)
    # The FIC ids of its contacts, separated by "|".
    fic_id: str = Field(default="", max_length=400, pattern=r"^[\d|]*$")


class RuleRow(_Row):
    tipo: str = Field(max_length=20)
    fic_id: str = Field(default="", max_length=20)
    nome: str = Field(default="", max_length=400)
    centro: str = Field(max_length=120)
    # Empty means every year (ADR-0007).
    anno: str = Field(default="", max_length=4)


class ConfigurationFile(_Row):
    versione: int = Field(ge=VERSION, le=VERSION)
    esportato_il: str = Field(default="", max_length=40)
    centri: list[CenterRow] = Field(default=[], max_length=2000)
    merceologie: list[SectorRow] = Field(default=[], max_length=2000)
    operatori: list[OperatorRow] = Field(default=[], max_length=20000)
    regole: list[RuleRow] = Field(default=[], max_length=20000)


class InvalidConfiguration(ValueError):
    """A file that cannot be loaded: the message says why."""


@dataclass
class ImportReport:
    sections: dict[str, imports.Report] = field(default_factory=dict)


def export_configuration(db: Session) -> dict:
    centers = [
        CenterRow(
            nome=center.name,
            citta=center.city or "",
            parole_chiave=center.keywords,
            fornitore=center.supplier.name if center.supplier else "",
            fornitore_fic_id=str(center.supplier.fic_id or "") if center.supplier else "",
            attivo="si" if center.is_active else "no",
        )
        for center in db.scalars(select(ShoppingCenter).order_by(ShoppingCenter.name))
    ]
    sectors = [
        SectorRow(nome=sector.name, parole_chiave=sector.keywords)
        for sector in db.scalars(select(Sector).order_by(Sector.name))
    ]
    # The same operator with two contacts on FIC: one row, and loading applies
    # it to both.
    operator_ids: dict[tuple[str, str], list[str]] = {}
    for name, fic_id, sector in db.execute(
        select(Counterparty.name, Counterparty.fic_id, Sector.name)
        .join(CounterpartySector, CounterpartySector.counterparty_id == Counterparty.id)
        .join(Sector, CounterpartySector.sector_id == Sector.id)
        .order_by(Counterparty.name, Counterparty.fic_id)
    ):
        ids = operator_ids.setdefault((name, sector), [])
        if fic_id:
            ids.append(str(fic_id))
    operators = [
        OperatorRow(operatore=name, merceologia=sector, fic_id="|".join(ids))
        for (name, sector), ids in operator_ids.items()
    ]
    rules = [
        RuleRow(**dict(zip(rules_io.ALL_COLUMNS, row, strict=True)))
        for row in rules_io.rule_rows(db)
    ]
    data = ConfigurationFile(
        versione=VERSION,
        esportato_il=datetime.now(UTC).isoformat(timespec="seconds"),
        centri=centers,
        merceologie=sectors,
        operatori=operators,
        regole=rules,
    )
    return data.model_dump()


def save(db: Session, path: Path) -> ConfigurationFile:
    data = export_configuration(db)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return ConfigurationFile.model_validate(data)


def read(path: Path) -> ConfigurationFile:
    # "-" means standard input: on the server the file arrives that way, inside
    # the container (docker compose exec -T ... - < file). Even from there we
    # read at most one byte past the limit.
    if str(path) == "-":
        raw = sys.stdin.buffer.read(MAX_BYTES + 1)
    else:
        with path.open("rb") as handle:
            raw = handle.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise InvalidConfiguration("file troppo grande")
    try:
        return ConfigurationFile.model_validate_json(raw)
    except ValidationError as error:
        # Only where the error is, never the value: the file contains names.
        where = sorted({".".join(str(part) for part in e["loc"]) for e in error.errors()})
        raise InvalidConfiguration(f"campi non validi: {', '.join(where[:10])}") from None


def import_configuration(db: Session, data: ConfigurationFile) -> ImportReport:
    """Centers before rules: the rules look them up by name."""
    report = ImportReport()
    steps = [
        ("centri", imports.import_centers, _center_rows(db, data.centri)),
        ("merceologie", imports.import_sectors, [r.model_dump() for r in data.merceologie]),
        ("operatori", imports.import_operator_sectors, _operator_rows(db, data.operatori)),
        ("regole", rules_io.import_rules, [r.model_dump() for r in data.regole]),
    ]
    for name, load, rows in steps:
        report.sections[name] = load(db, rows, recompute=False)
    engine.recompute(db)
    return report


# The center and sector loaders look suppliers and operators up by name. The
# name on FIC can change (the sync updates it), the id cannot: if the id in the
# file is found, we pass the current name. Otherwise the name in the file stays
# (old files without ids, one-off customers without an id).


def _names_by_fic_id(db: Session, ids: set[int], is_supplier: bool) -> dict[int, str]:
    if not ids:
        return {}
    rows = db.execute(
        select(Counterparty.fic_id, Counterparty.name).where(
            Counterparty.is_supplier.is_(is_supplier), Counterparty.fic_id.in_(ids)
        )
    )
    return {fic_id: name for fic_id, name in rows}


def _center_rows(db: Session, centers: list[CenterRow]) -> list[dict[str, str]]:
    ids = {int(c.fornitore_fic_id) for c in centers if c.fornitore_fic_id}
    names = _names_by_fic_id(db, ids, is_supplier=True)
    rows = []
    for center in centers:
        row = center.model_dump()
        if center.fornitore_fic_id and int(center.fornitore_fic_id) in names:
            row["fornitore"] = names[int(center.fornitore_fic_id)]
        rows.append(row)
    return rows


def _operator_rows(db: Session, operators: list[OperatorRow]) -> list[dict[str, str]]:
    def ids_of(operator: OperatorRow) -> list[int]:
        return [int(i) for i in operator.fic_id.split("|") if i]

    names = _names_by_fic_id(db, {i for o in operators for i in ids_of(o)}, is_supplier=False)
    rows = []
    for operator in operators:
        current = sorted({names[i] for i in ids_of(operator) if i in names})
        for name in current or [operator.operatore]:
            rows.append({**operator.model_dump(), "operatore": name})
    return rows
