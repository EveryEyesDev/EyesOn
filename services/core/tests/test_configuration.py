"""The configuration in a single file, from local to server."""

import json
from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import select

from app.attribution import configuration
from app.attribution.models import (
    CategoryRule,
    CounterpartyRule,
    CounterpartySector,
    DocumentAssignment,
    LineAllocation,
    Sector,
)
from app.contracts.models import ShoppingCenter
from app.fic.models import Counterparty, Direction, Document, DocumentLine


def seed(db):
    """The "local" side: centers, sectors, operators and rules, with two invoices."""
    landlord = Counterparty(name="Gestore Lucerna", is_supplier=True, fic_id=501)
    accountant = Counterparty(name="Studio Commercialista", is_supplier=True, fic_id=502)
    operator = Counterparty(name="Operatore Uno", is_supplier=False, fic_id=7)
    db.add_all([landlord, accountant, operator])
    db.flush()
    db.add_all(
        [
            ShoppingCenter(
                name="Lucerna", city="Castelvivo", keywords="lucerna", supplier_id=landlord.id
            ),
            ShoppingCenter(name="Chiuso", keywords="chiuso", is_active=False),
        ]
    )
    sector = Sector(name="Cosmetica", keywords="velluto")
    db.add(sector)
    db.flush()
    db.add(CounterpartySector(counterparty_id=operator.id, sector_id=sector.id))
    db.add(CounterpartyRule(counterparty_id=accountant.id, shopping_center_id=None))
    db.add(CategoryRule(category="presidio", shopping_center_id=None))
    for fic_id, party, text in ((1, landlord, "Canone"), (2, accountant, "Contabilità")):
        db.add(
            Document(
                fic_id=fic_id,
                direction=Direction.RECEIVED,
                doc_type="expense",
                number=str(fic_id),
                document_date=date(2026, 3, 1),
                counterparty=party,
                amount_net=Decimal("100"),
                amount_vat=Decimal("0"),
                amount_gross=Decimal("100"),
                lines=[
                    DocumentLine(
                        position=0, description=text, quantity=1, net_amount=Decimal("100")
                    )
                ],
            )
        )
    db.commit()


def wipe(db):
    """The "server" side: the same invoices, no configuration."""
    for model in (
        LineAllocation,
        CounterpartyRule,
        DocumentAssignment,
        CategoryRule,
        CounterpartySector,
        Sector,
        ShoppingCenter,
    ):
        db.query(model).delete()
    db.commit()


def test_export_and_load_everything(db, tmp_path):
    seed(db)
    path = tmp_path / "configurazione.json"
    saved = configuration.save(db, path)
    assert (len(saved.centri), len(saved.merceologie), len(saved.operatori)) == (2, 1, 1)
    assert len(saved.regole) == 2
    wipe(db)

    report = configuration.import_configuration(db, configuration.read(path))
    db.commit()

    assert {name: s.created for name, s in report.sections.items()} == {
        "centri": 2,
        "merceologie": 1,
        "operatori": 1,
        "regole": 2,
    }
    lucerna = db.scalar(select(ShoppingCenter).where(ShoppingCenter.name == "Lucerna"))
    assert (lucerna.city, lucerna.keywords, lucerna.supplier.name) == (
        "Castelvivo",
        "lucerna",
        "Gestore Lucerna",
    )
    closed = select(ShoppingCenter.is_active).where(ShoppingCenter.name == "Chiuso")
    assert db.scalar(closed) is False
    assert db.scalar(select(Sector.keywords)) == "velluto"
    assert db.scalar(select(CategoryRule.category)) == "presidio"
    # The attribution is already recomputed: the rent goes to its supplier's
    # center, the accountant is an overhead (no share).
    assert db.scalars(select(LineAllocation.shopping_center_id)).all() == [lucerna.id]


def test_loading_the_same_file_twice_does_not_duplicate(db, tmp_path):
    seed(db)
    path = tmp_path / "configurazione.json"
    configuration.save(db, path)

    report = configuration.import_configuration(db, configuration.read(path))

    assert all(s.created == 0 for s in report.sections.values())
    assert db.query(ShoppingCenter).count() == 2


@pytest.mark.parametrize(
    "change",
    [
        lambda data: data.update(versione=2),
        lambda data: data["centri"].append({"nome": "X", "colonna_strana": "1"}),
        lambda data: data["centri"].append({"nome": ""}),
        lambda data: data["centri"].append({"nome": "X", "attivo": "forse"}),
    ],
)
def test_wrong_file_is_rejected_without_showing_values(db, tmp_path, change):
    seed(db)
    path = tmp_path / "configurazione.json"
    configuration.save(db, path)
    data = json.loads(path.read_text(encoding="utf-8"))
    change(data)
    path.write_text(json.dumps(data), encoding="utf-8")

    with pytest.raises(configuration.InvalidConfiguration) as error:
        configuration.read(path)
    assert "Gestore" not in str(error.value)


def test_supplier_without_fic_id_is_found_by_name(db, tmp_path):
    seed(db)
    occasional = Counterparty(name="Fornitore Occasionale", is_supplier=True, fic_id=None)
    db.add(occasional)
    db.flush()
    db.add(CounterpartyRule(counterparty_id=occasional.id, shopping_center_id=None))
    db.commit()
    path = tmp_path / "configurazione.json"
    configuration.save(db, path)
    wipe(db)

    report = configuration.import_configuration(db, configuration.read(path))

    assert report.sections["regole"].warnings == []
    rule = db.scalar(
        select(CounterpartyRule).where(CounterpartyRule.counterparty_id == occasional.id)
    )
    assert rule is not None


def test_names_changed_on_fic_are_found_by_id(db, tmp_path):
    # Locally the names of a month ago, on the server the current ones: the
    # sync updates the name, the FIC id stays the same.
    seed(db)
    path = tmp_path / "configurazione.json"
    configuration.save(db, path)
    wipe(db)
    for party in db.scalars(select(Counterparty)):
        party.name = f"{party.name} (nuovo nome)"
    db.commit()

    report = configuration.import_configuration(db, configuration.read(path))

    assert report.sections["centri"].warnings == []
    assert report.sections["operatori"].warnings == []
    lucerna = db.scalar(select(ShoppingCenter).where(ShoppingCenter.name == "Lucerna"))
    assert lucerna.supplier.name == "Gestore Lucerna (nuovo nome)"
    assert db.query(CounterpartySector).count() == 1


def test_file_without_ids_still_works(db, tmp_path):
    seed(db)
    path = tmp_path / "configurazione.json"
    configuration.save(db, path)
    data = json.loads(path.read_text(encoding="utf-8"))
    for center in data["centri"]:
        del center["fornitore_fic_id"]
    for operator in data["operatori"]:
        del operator["fic_id"]
    path.write_text(json.dumps(data), encoding="utf-8")
    wipe(db)

    report = configuration.import_configuration(db, configuration.read(path))

    assert report.sections["centri"].warnings == []
    assert db.query(CounterpartySector).count() == 1
