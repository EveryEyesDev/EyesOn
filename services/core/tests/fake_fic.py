"""A fake Fatture in Cloud for tests: it answers like the v2 API, no network.

Responses have the shape documented by FIC (data, last_page, items_list...).
"""

import json
from typing import Any
from urllib.parse import parse_qs, urlparse

import httpx2

from app.fic.client import FicClient

COMPANY_ID = 4242


def issued_invoice(
    fic_id: int, *, date: str = "2026-03-01", net: str = "1000.00"
) -> dict[str, Any]:
    return {
        "id": fic_id,
        "type": "invoice",
        "number": fic_id,
        "numeration": "/A",
        "date": date,
        "entity": {"id": 7, "name": "Operatore Uno Srl", "vat_number": "IT01234567890"},
        "amount_net": net,
        "amount_vat": "220.00",
        "amount_gross": "1220.00",
        "subject": "Canone marzo",
        "items_list": [
            {"name": "Postazione CC Esempio", "qty": 1, "net_price": net, "vat": {"value": 22}},
        ],
    }


class FakeFic:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str, dict[str, list[str]]]] = []
        self.documents: dict[tuple[str, str], list[dict[str, Any]]] = {
            ("issued_documents", "invoice"): [
                issued_invoice(101),
                issued_invoice(102, net="500.00"),
            ],
            ("issued_documents", "credit_note"): [
                {
                    **issued_invoice(103, net="200.00"),
                    "type": "credit_note",
                    "amount_gross": "244.00",
                }
            ],
            ("received_documents", "expense"): [
                {
                    "id": 201,
                    "type": "expense",
                    "date": "2026-03-05",
                    "invoice_number": "FT-9",
                    "entity": {"id": 9, "name": "Centro Commerciale Esempio Spa"},
                    "amount_net": "600.00",
                    "amount_vat": "132.00",
                    "amount_gross": "732.00",
                    "description": "Canone spazio",
                    "category": " Locazione Esempio ",
                    "items_list": [{"name": "Canone", "qty": 1, "net_price": "600.00"}],
                }
            ],
            ("received_documents", "passive_credit_note"): [],
            # Proformas made on FIC: none, except in the tests that add them.
            ("issued_documents", "proforma"): [],
        }
        self.page_size = 100
        self.rate_limited_once = False
        # Paths where FIC answers 500, to simulate an outage.
        self.failing: set[str] = set()
        self.token_counter = 0
        # Documents the app asked to create (proformas only).
        self.created: list[dict[str, Any]] = []
        # XML of received electronic invoices, by FIC id.
        self.attachments: dict[int, str] = {}

    def client(self) -> FicClient:
        return FicClient(transport=httpx2.MockTransport(self.handle))

    def handle(self, request: httpx2.Request) -> httpx2.Response:
        url = urlparse(str(request.url))
        query = parse_qs(url.query)
        self.calls.append((request.method, url.path, query))

        # Attachments live on Amazon S3, not on the API.
        if url.hostname and url.hostname.endswith("amazonaws.com"):
            fic_id = int(url.path.strip("/").split(".")[0])
            return httpx2.Response(200, text=self.attachments[fic_id])

        if url.path == "/oauth/token":
            body = json.loads(request.content)
            self.token_counter += 1
            return httpx2.Response(
                200,
                json={
                    "token_type": "bearer",
                    "access_token": f"access-{body['grant_type']}-{self.token_counter}",
                    "refresh_token": f"refresh-{self.token_counter}",
                    "expires_in": 86400,
                },
            )
        if url.path == "/user/companies":
            return httpx2.Response(
                200,
                json={"data": {"companies": [{"id": COMPANY_ID, "name": "EyesOn Srl"}]}},
            )

        if any(part in url.path for part in self.failing):
            return httpx2.Response(500)
        if self.rate_limited_once:
            self.rate_limited_once = False
            return httpx2.Response(429, headers={"retry-after": "0"})

        parts = url.path.strip("/").split("/")  # ["c", "4242", "issued_documents"]
        if request.method == "POST" and parts[-1] == "issued_documents":
            document = json.loads(request.content)["data"]
            self.created.append(document)
            new_id = 9000 + len(self.created)
            return httpx2.Response(
                200, json={"data": {**document, "id": new_id, "number": len(self.created)}}
            )
        if len(parts) == 4 and parts[2] == "received_documents":
            fic_id = int(parts[3])
            url_xml = (
                f"https://fic.s3.eu-west-1.amazonaws.com/{fic_id}.xml"
                if fic_id in self.attachments
                else None
            )
            return httpx2.Response(200, json={"data": {"id": fic_id, "attachment_url": url_xml}})
        if len(parts) == 3 and parts[0] == "c":
            docs = self.documents[(parts[2], query["type"][0])]
            page = int(query.get("page", ["1"])[0])
            start = (page - 1) * self.page_size
            last_page = max(1, -(-len(docs) // self.page_size))
            return httpx2.Response(
                200,
                json={
                    "current_page": page,
                    "last_page": last_page,
                    "data": docs[start : start + self.page_size],
                },
            )
        return httpx2.Response(404)
