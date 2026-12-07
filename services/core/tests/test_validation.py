from fastapi.testclient import TestClient

from app.main import create_app
from tests.helpers import ORIGIN


def test_validation_error_does_not_echo_the_submitted_values():
    # No database: the request is discarded earlier, because the password is
    # longer than the 128 characters allowed.
    client = TestClient(create_app(), base_url=ORIGIN, headers={"Origin": ORIGIN})
    long_password = "segreta-" * 20
    response = client.post(
        "/api/auth/login", json={"email": "mario@esempio.it", "password": long_password}
    )

    assert response.status_code == 422
    assert "segreta-" not in response.text
    # The useful information stays: which field and why.
    detail = response.json()["detail"][0]
    assert detail["loc"] == ["body", "password"]
    assert detail["type"] == "string_too_long"
