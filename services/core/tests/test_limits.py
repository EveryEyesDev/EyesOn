"""Limit on the size of the request body."""

from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

from app.limits import MAX_BODY_BYTES, BodySizeLimit


def small_app() -> TestClient:
    # Minimal app with a 10-byte limit: no need to send 8 MB to prove it.
    app = FastAPI()

    @app.post("/eco")
    async def echo(request: Request) -> dict[str, int]:
        return {"bytes": len(await request.body())}

    app.add_middleware(BodySizeLimit, max_bytes=10)
    return TestClient(app)


def test_body_within_the_limit():
    assert small_app().post("/eco", content=b"x" * 10).json() == {"bytes": 10}


def test_declared_body_too_large():
    response = small_app().post("/eco", content=b"x" * 11)
    assert response.status_code == 413
    assert response.json() == {"detail": "Richiesta troppo grande"}


def test_chunked_body_without_declared_size():
    # A generator makes the request "chunked", without Content-Length.
    def pieces():
        for _ in range(5):
            yield b"xxxx"

    assert small_app().post("/eco", content=pieces()).status_code == 413


def test_limit_is_active_on_the_real_app(client):
    response = client.post(
        "/api/auth/login",
        content=b"{}",
        headers={"Content-Type": "application/json", "Content-Length": str(MAX_BODY_BYTES + 1)},
    )
    assert response.status_code == 413
