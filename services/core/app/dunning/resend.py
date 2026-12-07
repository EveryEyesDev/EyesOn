"""Client for the Resend API, the service that sends the emails (ADR-0011).

A single call: POST https://api.resend.com/emails with sender, recipient,
subject and body. The sender must belong to a domain verified on Resend (DNS
records), otherwise Resend refuses it.
"""

from typing import Any

import httpx2

API_URL = "https://api.resend.com"
TIMEOUT_SECONDS = 20


class ResendError(Exception):
    """Error while talking to Resend. The message is meant for the user."""


class ResendClient:
    def __init__(self, api_key: str, transport: httpx2.BaseTransport | None = None) -> None:
        self._http = httpx2.Client(
            base_url=API_URL,
            headers={"Authorization": f"Bearer {api_key}"},
            timeout=TIMEOUT_SECONDS,
            transport=transport,
        )

    def close(self) -> None:
        self._http.close()

    def send(
        self,
        *,
        sender: str,
        to: str,
        subject: str,
        text: str,
        html: str,
        reply_to: str | None,
        idempotency_key: str,
    ) -> str:
        """Send the email and return the Resend id.

        The idempotency key makes sure that, if the same request arrives twice
        (double click, retry after a network error), Resend sends a single
        email.
        """
        body: dict[str, Any] = {
            "from": sender,
            "to": [to],
            "subject": subject,
            "text": text,
            "html": html,
        }
        if reply_to:
            body["reply_to"] = [reply_to]
        try:
            response = self._http.post(
                "/emails", json=body, headers={"Idempotency-Key": idempotency_key}
            )
        except httpx2.HTTPError:
            raise ResendError("Resend non risponde: riprova tra qualche minuto") from None
        if response.status_code >= 400:
            raise ResendError(_message(response))
        return str(response.json().get("id") or "")


def _message(response: httpx2.Response) -> str:
    try:
        detail = str(response.json().get("message") or "")
    except ValueError:
        detail = ""
    if response.status_code in (401, 403):
        return (
            "Resend rifiuta la chiave o il mittente: controlla RESEND_API_KEY e che il "
            "dominio del mittente sia verificato su Resend"
        )
    if response.status_code == 429:
        return "Troppi invii in poco tempo: riprova tra un minuto"
    # Anything else (invalid address...) is reported by Resend, in English.
    return f"Resend non ha mandato l'email: {detail or response.status_code}"
