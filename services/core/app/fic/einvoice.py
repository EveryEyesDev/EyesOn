"""The useful text of electronic invoices (ADR-0007).

Some suppliers write the center only in the e-invoice XML, not in the lines
Fatture in Cloud shows: full descriptions ("presso il centro commerciale Corte
Smeraldo"), the contract code ("4426100317", where 44261 is the building),
management data ("Cod Cntr 000123456A78901").

For received documents that are still without a center after the sync, the XML
is downloaded once from FIC and its useful text is saved in
Document.einvoice_text. The engine reads it like the document heading.

Security (OWASP):
- no XML parser: a crafted XML can contain entity "bombs" that blow up in
  memory. We only look for a few known tags with fixed expressions and decode
  only the standard entities (&amp; etc.);
- the attachment is only downloaded over HTTPS and only from FIC's Amazon S3
  space (no internal addresses, no SSRF), with a size limit.
"""

import html
import logging
import re
from urllib.parse import urlparse

from sqlalchemy import exists, extract, select
from sqlalchemy.orm import Session

from app.attribution.models import LineAllocation
from app.auth.security import utc_now
from app.fic.client import FicClient, FicError
from app.fic.models import Direction, Document, DocumentLine

logger = logging.getLogger(__name__)

# How many XML files at most per sync: the first pass on an old year must not
# take hours. The rest arrive with the next sync.
LIMIT_PER_RUN = 300
MAX_BYTES = 5 * 1024 * 1024
ALLOWED_HOST = re.compile(r"(^|\.)(amazonaws\.com|fattureincloud\.it)$")
MAX_TEXT = 4000

# Technical text that appears in many invoices and says nothing.
NOISE = re.compile(
    r"^(versione #|bonifico bancario|informazioni documento|riga ausiliaria|eyeson)",
    re.IGNORECASE,
)


def extract_text(xml: str) -> str:
    """The parts of the XML that can tell where the position is."""
    parts: list[str] = []
    for contract in re.findall(r"<DatiContratto>(.*?)</DatiContratto>", xml, flags=re.S):
        for code in re.findall(r"<IdDocumento>(.*?)</IdDocumento>", contract, flags=re.S):
            parts.append(f"contratto {code}")
    for tag in ("Causale", "Descrizione", "RiferimentoTesto"):
        parts += re.findall(rf"<{tag}>(.*?)</{tag}>", xml, flags=re.S)
    seen: list[str] = []
    for part in parts:
        text = " ".join(html.unescape(part).split())
        if text and not NOISE.match(text) and text.lower() not in (s.lower() for s in seen):
            seen.append(text)
    return " | ".join(seen)[:MAX_TEXT]


def safe_url(url: str) -> bool:
    parsed = urlparse(url)
    return parsed.scheme == "https" and bool(ALLOWED_HOST.search(parsed.hostname or ""))


def enrich(db: Session, client: FicClient, token: str, company_id: int, year: int) -> int:
    """Read the XML of the year's electronic expenses that still have no
    center. Return how many documents were read.
    """
    attributed = exists().where(
        LineAllocation.document_line_id == DocumentLine.id, DocumentLine.document_id == Document.id
    )
    documents = db.scalars(
        select(Document)
        .where(
            Document.direction == Direction.RECEIVED,
            Document.einvoice.is_(True),
            Document.einvoice_read_at.is_(None),
            extract("year", Document.document_date) == year,
            ~attributed,
        )
        .order_by(Document.amount_net.desc())
        .limit(LIMIT_PER_RUN)
    ).all()
    read = 0
    for document in documents:
        try:
            url = client.received_attachment_url(token, company_id, document.fic_id)
            if url and safe_url(url):
                document.einvoice_text = extract_text(client.download(url, MAX_BYTES)) or None
        except FicError as error:
            # An attachment that cannot be read does not stop the sync: it is
            # retried next time.
            logger.warning("Could not read the XML of expense %s: %s", document.fic_id, error)
            continue
        document.einvoice_read_at = utc_now()
        read += 1
    db.flush()
    return read
