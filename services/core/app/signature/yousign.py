"""HTTP client for the YouSign v3 API and webhook verification (ADR-0010).

Reference: https://developers.yousign.com (API v3). Flow:
1. create the signature request;
2. upload the contract PDF;
3. add the signer with the position of the signature on the PDF;
4. activate the request: YouSign emails the signer. When the signer signs (or
   declines, or the request expires), YouSign calls our webhook.

Tested against the sandbox: creation, PDF upload and signer with the signature
box are accepted as they are. The sandbox only activates the request if the
signer's email belongs to a user of the YouSign account: to try it, sign with
your own email.
"""

import hashlib
import hmac
from typing import Any

import httpx2

PRODUCTION_URL = "https://api.yousign.app/v3"
SANDBOX_URL = "https://api-sandbox.yousign.app/v3"
TIMEOUT_SECONDS = 30

# YouSign messages that the app users need to understand (in Italian).
KNOWN_ERRORS = {
    "recipient email must belong to your organization": (
        "Nella prova (sandbox) YouSign accetta come firmatario solo l'email di un "
        "utente del vostro account YouSign: usa la tua"
    ),
}


class YousignError(Exception):
    """Error while talking to YouSign. The message is meant for the user."""


def verify_webhook(body: bytes, header: str | None, secret: str) -> bool:
    """Does the webhook really come from YouSign? YouSign signs the request
    body with HMAC-SHA256 and the shared secret, and puts the result in the
    X-Yousign-Signature-256 header ("sha256=<hex>"). Without the secret nobody
    can produce a valid signature.
    """
    if not header or not secret:
        return False
    expected = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    # Constant-time comparison (see auth/security.py, verify_totp).
    return hmac.compare_digest(expected, header.strip())


class YousignClient:
    def __init__(
        self, api_key: str, sandbox: bool, transport: httpx2.BaseTransport | None = None
    ) -> None:
        self._http = httpx2.Client(
            base_url=SANDBOX_URL if sandbox else PRODUCTION_URL,
            headers={"Authorization": f"Bearer {api_key}"},
            timeout=TIMEOUT_SECONDS,
            transport=transport,
        )

    def close(self) -> None:
        self._http.close()

    def send_for_signature(
        self, name: str, pdf: bytes, filename: str, signer: dict[str, str], page: int
    ) -> str:
        """Create, fill and activate a signature request. Return its id."""
        request = self._call(
            "POST",
            "/signature_requests",
            json={"name": name[:255], "delivery_mode": "email", "timezone": "Europe/Rome"},
        )
        request_id = request["id"]
        try:
            self._fill_and_activate(request_id, pdf, filename, signer, page)
        except YousignError:
            # No half-built drafts on YouSign: delete it and start over.
            try:
                self._raw("DELETE", f"/signature_requests/{request_id}")
            except YousignError:
                pass
            raise
        return request_id

    def _fill_and_activate(
        self, request_id: str, pdf: bytes, filename: str, signer: dict[str, str], page: int
    ) -> None:
        document = self._call(
            "POST",
            f"/signature_requests/{request_id}/documents",
            files={"file": (filename, pdf, "application/pdf")},
            data={"nature": "signable_document"},
        )
        self._call(
            "POST",
            f"/signature_requests/{request_id}/signers",
            json={
                "info": {**signer, "locale": "it"},
                "signature_level": "electronic_signature",
                "signature_authentication_mode": "otp_email",
                # Signature at the bottom right of the last page, above "Firma
                # dell'Operatore" in the template. Coordinates in points (A4:
                # 595x842).
                "fields": [
                    {
                        "document_id": document["id"],
                        "type": "signature",
                        "page": page,
                        "x": 330,
                        "y": 720,
                    }
                ],
            },
        )
        self._call("POST", f"/signature_requests/{request_id}/activate")

    def cancel(self, request_id: str) -> None:
        self._call(
            "POST",
            f"/signature_requests/{request_id}/cancel",
            json={"reason": "contractualization_aborted"},
        )

    def download_signed(self, request_id: str) -> bytes:
        response = self._raw("GET", f"/signature_requests/{request_id}/documents/download")
        return response.content

    def _call(self, method: str, path: str, **kwargs: Any) -> dict[str, Any]:
        response = self._raw(method, path, **kwargs)
        return response.json() if response.content else {}

    def _raw(self, method: str, path: str, **kwargs: Any) -> httpx2.Response:
        try:
            response = self._http.request(method, path, **kwargs)
        except httpx2.HTTPError as error:
            raise YousignError("YouSign non risponde, riprova tra poco") from error
        if response.status_code == 401:
            raise YousignError("La chiave API di YouSign non è valida")
        if response.status_code >= 400:
            raise YousignError(_message(response))
        return response


def _message(response: httpx2.Response) -> str:
    """The reason for the error, if YouSign gives one: "detail" in the JSON.
    Known cases in Italian; the others next to the status code, shortened.
    """
    base = f"YouSign ha risposto con un errore ({response.status_code})"
    try:
        detail = str(response.json().get("detail") or "")
    except (ValueError, AttributeError):
        detail = ""
    for needle, text in KNOWN_ERRORS.items():
        if needle in detail.lower():
            return text
    return f"{base}: {detail[:200]}" if detail else base
