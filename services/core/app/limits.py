"""Limit on the request body size (see docs/security.md).

Without a limit anyone who can reach the backend could send a huge body and
make the server run out of memory: FastAPI reads the whole JSON before
validating it. The limit applies to every API, including the ones that need a
login (the session check comes after the body is read).

It is a "pure" ASGI middleware and not an @app.middleware("http") because it
has to count bytes as they arrive: whoever sends the body in chunks does not
declare the size in the Content-Length header.
"""

import json

from starlette.types import ASGIApp, Message, Receive, Scope, Send

# The largest file we accept is the bank statement: 5 MB, which becomes about
# 6.7 MB as base64 inside the JSON (see app/bank/routes.py).
MAX_BODY_BYTES = 8 * 1024 * 1024


class BodyTooLarge(Exception):
    pass


class BodySizeLimit:
    def __init__(self, app: ASGIApp, max_bytes: int = MAX_BODY_BYTES) -> None:
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        declared = dict(scope["headers"]).get(b"content-length", b"")
        if declared.isdigit() and int(declared) > self.max_bytes:
            await _reject(send)
            return

        received = 0
        response_started = False

        async def counting_receive() -> Message:
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > self.max_bytes:
                    raise BodyTooLarge
            return message

        async def tracking_send(message: Message) -> None:
            nonlocal response_started
            if message["type"] == "http.response.start":
                response_started = True
            await send(message)

        try:
            await self.app(scope, counting_receive, tracking_send)
        except BodyTooLarge:
            # The body is read before answering, so here the response has never
            # started; the check is just in case.
            if not response_started:
                await _reject(send)


async def _reject(send: Send) -> None:
    body = json.dumps({"detail": "Richiesta troppo grande"}).encode()
    await send(
        {
            "type": "http.response.start",
            "status": 413,
            "headers": [
                (b"content-type", b"application/json"),
                (b"content-length", str(len(body)).encode()),
            ],
        }
    )
    await send({"type": "http.response.body", "body": body})
