from datetime import date, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import select

from app.auth.models import Role
from app.config import get_settings
from app.fic.models import Counterparty
from app.fic.routes import get_fic_client_factory
from app.proforma.models import Proforma
from tests.fake_fic import FakeFic
from tests.helpers import create_user, log_in
from tests.test_contracts import contract_body, new_center


@pytest.fixture
def setup(client, db):
    """Accounting user, one center, one FIC client and a linked contract."""
    _, secret = create_user(db, "amm@esempio.it", Role.AMMINISTRAZIONE)
    log_in(client, "amm@esempio.it", secret)
    customer = Counterparty(fic_id=77, name="Operatore Uno Srl", is_supplier=False)
    db.add(customer)
    db.commit()
    center = new_center(client)
    contract = client.post(
        "/api/contracts", json=contract_body(center["id"], client_id=customer.id)
    ).json()
    return contract


@pytest.fixture
def fic(client, monkeypatch):
    monkeypatch.setenv("FIC_CLIENT_ID", "id-di-prova")
    monkeypatch.setenv("FIC_CLIENT_SECRET", "segreto-di-prova")
    get_settings.cache_clear()
    fake = FakeFic()
    client.app.dependency_overrides[get_fic_client_factory] = lambda: fake.client
    return fake


def connect_fic(client, db):
    """Connects the fake FIC (needs an admin), then switches back to the previous user."""
    from urllib.parse import parse_qs, urlparse

    _, secret = create_user(db, "admin@esempio.it", Role.ADMIN)
    log_in(client, "admin@esempio.it", secret)
    url = client.post("/api/integrations/fic/connect").json()["authorization_url"]
    state = parse_qs(urlparse(url).query)["state"][0]
    client.get(
        "/api/integrations/fic/callback",
        params={"code": "c", "state": state},
        follow_redirects=False,
    )


def test_single_proforma_from_the_contract(client, setup):
    created = client.post(f"/api/contracts/{setup['id']}/proforma", json={"split": "unico"}).json()
    assert len(created) == 1
    proforma = created[0]
    assert proforma["status"] == "bozza"
    assert Decimal(proforma["amount_net"]) == Decimal("63600.00")
    # 22% VAT from the default template.
    assert Decimal(proforma["amount_gross"]) == Decimal("77592.00")
    assert "Isola centrale" in proforma["description"]
    assert proforma["due_date"] == str(date.today() + timedelta(days=15))


def test_one_proforma_per_period(client, setup):
    created = client.post(
        f"/api/contracts/{setup['id']}/proforma", json={"split": "per_periodo"}
    ).json()
    assert [Decimal(p["amount_net"]) for p in created] == [Decimal("57600.00"), Decimal("6000.00")]
    assert "Natale" in created[1]["description"]


def test_proforma_template_can_be_edited(client, setup):
    settings = client.get("/api/proforma-settings").json()
    settings.update(vat_rate="10", payment_days=30, line_template="Spazio [Centro commerciale]")
    assert client.put("/api/proforma-settings", json=settings).status_code == 200

    proforma = client.post(f"/api/contracts/{setup['id']}/proforma", json={}).json()[0]
    assert Decimal(proforma["amount_gross"]) == Decimal("69960.00")
    assert proforma["description"] == "Spazio Lucerna"


def test_issuing_on_fic_creates_only_a_proforma(client, db, setup, fic):
    proforma = client.post(f"/api/contracts/{setup['id']}/proforma", json={}).json()[0]
    connect_fic(client, db)

    response = client.post(f"/api/proforma/{proforma['id']}/emit")
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "emesso"
    assert len(fic.created) == 1
    sent = fic.created[0]
    assert sent["type"] == "proforma"
    assert sent["entity"] == {"id": 77}
    assert sent["items_list"][0]["net_price"] == 63600.0
    # It cannot be issued twice.
    assert client.post(f"/api/proforma/{proforma['id']}/emit").status_code == 409
    assert len(fic.created) == 1


def test_without_fic_client_it_is_not_issued(client, db, setup, fic):
    contract_id = setup["id"]
    body = contract_body(setup["shopping_center_id"])  # same contract, without a FIC client
    client.put(f"/api/contracts/{contract_id}", json=body)
    proforma = client.post(f"/api/contracts/{contract_id}/proforma", json={}).json()[0]
    connect_fic(client, db)
    response = client.post(f"/api/proforma/{proforma['id']}/emit")
    assert response.status_code == 409
    assert fic.created == []


def test_proforma_states(client, db, setup, fic):
    proforma = client.post(f"/api/contracts/{setup['id']}/proforma", json={}).json()[0]
    url = f"/api/proforma/{proforma['id']}/status"
    # A draft cannot be paid: it has to be issued first.
    assert client.post(url, json={"status": "pagato"}).status_code == 409

    connect_fic(client, db)
    client.post(f"/api/proforma/{proforma['id']}/emit")
    paid = client.post(url, json={"status": "pagato", "paid_on": "2026-03-10"}).json()
    assert paid["paid_on"] == "2026-03-10"
    assert client.post(url, json={"status": "fatturato"}).json()["status"] == "fatturato"
    # Invoiced is the final state.
    assert client.post(url, json={"status": "annullato"}).status_code == 409


def test_cancelled_contract_no_proforma(client, db, setup):
    client.post(f"/api/contracts/{setup['id']}/status", json={"status": "annullato"})
    assert client.post(f"/api/contracts/{setup['id']}/proforma", json={}).status_code == 409
    assert db.scalar(select(Proforma)) is None


def test_client_linked_even_on_a_signed_contract(client, db, setup):
    """The FIC client is not in the signed text: it can be linked even after signing (ADR-0024)."""
    from app.contracts.models import Contract, ContractStatus

    contract_id = setup["id"]
    supplier = Counterparty(fic_id=88, name="Centro Fornitore Spa", is_supplier=True)
    other = Counterparty(fic_id=99, name="Operatore Due Srl", is_supplier=False)
    db.add_all([supplier, other])
    db.get(Contract, contract_id).status = ContractStatus.FIRMATO
    db.commit()

    url = f"/api/contracts/{contract_id}/client"
    linked = client.put(url, json={"client_id": other.id})
    assert linked.status_code == 200, linked.text
    assert linked.json()["client_name"] == "Operatore Due Srl"
    assert linked.json()["status"] == "firmato"
    # A supplier is not a client; neither is an id that does not exist.
    assert client.put(url, json={"client_id": supplier.id}).status_code == 400
    assert client.put(url, json={"client_id": 999999}).status_code == 404
    # The rest of the signed contract stays locked.
    body = contract_body(setup["shopping_center_id"], client_id=other.id)
    assert client.put(f"/api/contracts/{contract_id}", json=body).status_code == 409
    # Unlinking is allowed.
    assert client.put(url, json={"client_id": None}).json()["client_id"] is None


def test_preview_before_issuing(client, db, setup, fic):
    contract_id = setup["id"]
    client.put(f"/api/contracts/{contract_id}/client", json={"client_id": None})
    proforma = client.post(f"/api/contracts/{contract_id}/proforma", json={}).json()[0]
    url = f"/api/proforma/{proforma['id']}/preview"

    first = client.get(url).json()
    assert first["customer"] is None
    assert first["demo"] is False
    assert len(first["problems"]) == 2  # client missing and FIC not connected
    assert Decimal(first["amount_vat"]) == Decimal(proforma["amount_gross"]) - Decimal(
        proforma["amount_net"]
    )

    customer = db.scalar(select(Counterparty).where(Counterparty.fic_id == 77))
    client.put(f"/api/contracts/{contract_id}/client", json={"client_id": customer.id})
    connect_fic(client, db)
    ready = client.get(url).json()
    assert ready["customer"]["name"] == "Operatore Uno Srl"
    assert ready["problems"] == []
    # The preview writes nothing to FIC.
    assert fic.created == []
    client.post(f"/api/proforma/{proforma['id']}/emit")
    assert len(fic.created) == 1
    # Issued: the preview says it is no longer a draft.
    assert client.get(url).json()["problems"] == [
        "Il proforma non è più in bozza: è già stato emesso o annullato"
    ]


def test_demo_proforma_issued_without_fic(client, db, setup, fic):
    """A demo proforma never goes to Fatture in Cloud, not even with FIC connected."""
    from app import demo

    demo.load(db)
    db.commit()
    connect_fic(client, db)
    draft = db.scalar(select(Proforma).join(Proforma.contract).where(Proforma.status == "bozza"))
    assert demo.is_demo_proforma(draft) is False  # a draft has no number yet
    preview = client.get(f"/api/proforma/{draft.id}/preview").json()
    assert preview["demo"] is True
    assert preview["problems"] == []  # no FIC client required

    emitted = client.post(f"/api/proforma/{draft.id}/emit")
    assert emitted.status_code == 200, emitted.text
    assert emitted.json()["fic_number"] == f"DEMO-{draft.id}"
    assert fic.created == []
    # And demo-remove takes it away with the rest.
    demo.remove(db)
    db.commit()
    assert db.get(Proforma, draft.id) is None
