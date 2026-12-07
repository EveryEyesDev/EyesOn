"""HTTP client for the Fatture in Cloud v2 API (ADR-0006).

This module only knows how to talk to FIC: URLs, authentication, pagination,
rate limits. What to do with the data is up to sync.py.

Reference: https://developers.fattureincloud.it (API v2).
"""

import time
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlencode

import httpx2

API_BASE = "https://api-v2.fattureincloud.it"
AUTHORIZE_URL = f"{API_BASE}/oauth/authorize"
TOKEN_URL = f"{API_BASE}/oauth/token"

# Least privilege: read customers, suppliers, invoices and expenses. Write only
# proformas, which the app has to be able to create.
SCOPES = [
    "entity.clients:r",
    "entity.suppliers:r",
    "issued_documents.invoices:r",
    "issued_documents.credit_notes:r",
    "issued_documents.proformas:a",
    "received_documents:r",
]

# FIC returns at most 100 documents per page.
PAGE_SIZE = 100
# After a 429 (too many requests) we wait and retry, at most 3 times, so we
# never get stuck forever.
MAX_RETRIES = 3
TIMEOUT_SECONDS = 30


class FicError(Exception):
    """Error while talking to FIC. The message is meant for the user."""


@dataclass
class TokenSet:
    access_token: str
    refresh_token: str
    expires_in: int


def authorization_url(client_id: str, redirect_uri: str, state: str) -> str:
    """The FIC page where the admin authorises the app."""
    query = urlencode(
        {
            "response_type": "code",
            "client_id": client_id,
            "redirect_uri": redirect_uri,
            "scope": " ".join(SCOPES),
            "state": state,
        }
    )
    return f"{AUTHORIZE_URL}?{query}"


class FicClient:
    def __init__(self, transport: httpx2.BaseTransport | None = None) -> None:
        # transport is for tests: fake responses instead of the real network.
        self._http = httpx2.Client(timeout=TIMEOUT_SECONDS, transport=transport)

    def close(self) -> None:
        self._http.close()

    # --- OAuth ---------------------------------------------------------------

    def exchange_code(
        self, code: str, client_id: str, client_secret: str, redirect_uri: str
    ) -> TokenSet:
        return self._token_request(
            {
                "grant_type": "authorization_code",
                "client_id": client_id,
                "client_secret": client_secret,
                "redirect_uri": redirect_uri,
                "code": code,
            }
        )

    def refresh(self, refresh_token: str, client_id: str, client_secret: str) -> TokenSet:
        return self._token_request(
            {
                "grant_type": "refresh_token",
                "client_id": client_id,
                "client_secret": client_secret,
                "refresh_token": refresh_token,
            }
        )

    def _token_request(self, payload: dict[str, str]) -> TokenSet:
        response = self._http.post(TOKEN_URL, json=payload)
        if response.status_code != 200:
            raise FicError(
                "Fatture in Cloud ha rifiutato l'autorizzazione, riprova il collegamento"
            )
        data = response.json()
        return TokenSet(
            access_token=data["access_token"],
            refresh_token=data["refresh_token"],
            expires_in=int(data.get("expires_in", 86400)),
        )

    # --- Data ----------------------------------------------------------------

    def companies(self, access_token: str) -> list[dict[str, Any]]:
        data = self._get(access_token, "/user/companies")
        return [{"id": c["id"], "name": c["name"]} for c in data["data"]["companies"]]

    def issued_documents(
        self, access_token: str, company_id: int, doc_type: str, year: int
    ) -> Iterator[dict[str, Any]]:
        yield from self._paginate(access_token, f"/c/{company_id}/issued_documents", doc_type, year)

    def received_documents(
        self, access_token: str, company_id: int, doc_type: str, year: int
    ) -> Iterator[dict[str, Any]]:
        yield from self._paginate(
            access_token, f"/c/{company_id}/received_documents", doc_type, year
        )

    def received_attachment_url(
        self, access_token: str, company_id: int, document_id: int
    ) -> str | None:
        """The URL of the XML of an electronic expense. FIC returns it signed
        and short-lived, so it is requested right before downloading.
        """
        data = self._get(
            access_token,
            f"/c/{company_id}/received_documents/{document_id}",
            params={"fieldset": "detailed"},
        )
        return data["data"].get("attachment_url") or None

    def download(self, url: str, max_bytes: int) -> str:
        """Download the FIC attachment: a signed Amazon S3 URL, so no app token
        is sent. The caller checks the URL.
        """
        try:
            with self._http.stream("GET", url) as response:
                if response.status_code != 200:
                    raise FicError("Allegato non disponibile")
                data = b""
                for chunk in response.iter_bytes():
                    data += chunk
                    if len(data) > max_bytes:
                        raise FicError("Allegato troppo grande")
        except httpx2.HTTPError as error:
            raise FicError("Allegato non raggiungibile") from error
        return data.decode("utf-8", errors="replace")

    def create_proforma(
        self, access_token: str, company_id: int, document: dict[str, Any]
    ) -> dict[str, Any]:
        """Create a proforma on FIC. This is the ONLY write the app ever does
        on FIC.

        Hard rule: the app never creates invoices. An invoice issued by mistake
        goes to the Italian e-invoicing system (SdI), has fiscal value and
        cannot be deleted. That is why the check lives here, at the last point
        before the network, and not only in the callers: any type other than
        "proforma" is refused before contacting FIC. On top of that the app
        only asks FIC for write permission on proformas (SCOPES).
        """
        if document.get("type") != "proforma":
            raise FicError("Il gestionale può creare solo proforma, mai fatture")
        response = self._request(
            "POST", access_token, f"/c/{company_id}/issued_documents", json={"data": document}
        )
        return response.json()["data"]

    def _paginate(
        self, access_token: str, path: str, doc_type: str, year: int
    ) -> Iterator[dict[str, Any]]:
        # yield: returns one document at a time while going through the pages,
        # without keeping the whole year in memory.
        page = 1
        while True:
            data = self._get(
                access_token,
                path,
                params={
                    "type": doc_type,
                    "fieldset": "detailed",
                    "per_page": PAGE_SIZE,
                    "page": page,
                    "q": f"date >= '{year}-01-01' and date <= '{year}-12-31'",
                    "sort": "date",
                },
            )
            yield from data["data"]
            if page >= int(data.get("last_page") or 1):
                return
            page += 1

    def _get(
        self, access_token: str, path: str, params: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        return self._request("GET", access_token, path, params=params).json()

    def _request(self, method: str, access_token: str, path: str, **kwargs: Any) -> httpx2.Response:
        for attempt in range(MAX_RETRIES + 1):
            try:
                response = self._http.request(
                    method,
                    f"{API_BASE}{path}",
                    headers={"Authorization": f"Bearer {access_token}"},
                    **kwargs,
                )
            except httpx2.HTTPError as error:
                raise FicError("Fatture in Cloud non risponde, riprova tra poco") from error

            if response.status_code == 429 and attempt < MAX_RETRIES:
                # FIC says how many seconds to wait; if it does not, 2, 4, 8...
                wait = int(response.headers.get("retry-after") or 2 ** (attempt + 1))
                time.sleep(min(wait, 60))
                continue
            if response.status_code == 401:
                raise FicError("Il collegamento con Fatture in Cloud è scaduto: ricollegalo")
            if response.status_code == 403:
                raise FicError("L'account Fatture in Cloud non ha i permessi necessari")
            if response.status_code >= 400:
                raise FicError(
                    f"Fatture in Cloud ha risposto con un errore ({response.status_code})"
                )
            return response
        raise FicError("Fatture in Cloud sta limitando le richieste, riprova tra qualche minuto")
