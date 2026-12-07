from fastapi.testclient import TestClient

from app.config import get_settings
from app.database import database_is_reachable
from app.main import create_app

# These tests do not use the database: the base configuration comes from the
# "settings" fixture in conftest.py, and we decide the database state by
# replacing the check.


def client_with_database(reachable: bool) -> TestClient:
    app = create_app()
    app.dependency_overrides[database_is_reachable] = lambda: reachable
    return TestClient(app)


def test_health_ok_when_the_database_answers():
    response = client_with_database(reachable=True).get("/api/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "ok"}


def test_health_503_when_the_database_does_not_answer():
    response = client_with_database(reachable=False).get("/api/health")
    assert response.status_code == 503
    # The client must not receive technical details about the error.
    assert response.json() == {"status": "unavailable", "database": "unreachable"}


def test_live_answers_without_asking_the_database():
    app = create_app()

    def database_vietato() -> bool:
        raise AssertionError("/api/health/live must not query the database")

    app.dependency_overrides[database_is_reachable] = database_vietato
    response = TestClient(app).get("/api/health/live")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_unauthorised_host_is_rejected():
    client = client_with_database(reachable=True)
    response = client.get("/api/health", headers={"Host": "sito-malevolo.example"})
    assert response.status_code == 400


def test_api_docs_are_off_in_production(monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "production")
    get_settings.cache_clear()
    client = TestClient(create_app())
    assert client.get("/api/docs").status_code == 404
    assert client.get("/api/openapi.json").status_code == 404
