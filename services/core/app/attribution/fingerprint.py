"""Attribution fingerprint: compare two databases (say, a laptop and the
server) without going through them row by row.

For every year: how many documents and lines, how much is attributed to centers
and how much is left without one, and a SHA-256 digest of all the shares.
Shares are described with what is the same in both databases (Fatture in Cloud
ids, line position, center name, amount, method), never with internal ids,
which change from one database to the other.

If two databases have the same documents and the same configuration, the
digests match: attribution is deterministic (see the tests). When a year
differs, the totals tell you where to look.
"""

import hashlib
from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy import extract, func, select
from sqlalchemy.orm import Session

from app.attribution.models import LineAllocation
from app.contracts.models import ShoppingCenter
from app.fic.models import Direction, Document, DocumentLine

ZERO = Decimal("0")


@dataclass
class YearPrint:
    year: int
    documents: int
    lines: int
    revenue: Decimal
    cost: Decimal
    unassigned_revenue: Decimal
    unassigned_cost: Decimal
    digest: str


def fingerprint(db: Session) -> list[YearPrint]:
    names = dict(db.execute(select(ShoppingCenter.id, ShoppingCenter.name)).all())
    year = extract("year", Document.document_date)

    counts = {
        int(y): (docs, lines)
        for y, docs, lines in db.execute(
            select(year, func.count(func.distinct(Document.id)), func.count(DocumentLine.id))
            .join(DocumentLine, DocumentLine.document_id == Document.id, isouter=True)
            .group_by(year)
        )
    }
    rows: dict[int, list[str]] = defaultdict(list)
    totals: dict[int, dict[str, Decimal]] = defaultdict(lambda: defaultdict(lambda: ZERO))
    for y, direction, fic_id, position, center, amount, method in db.execute(
        select(
            year,
            Document.direction,
            Document.fic_id,
            DocumentLine.position,
            LineAllocation.shopping_center_id,
            LineAllocation.amount,
            LineAllocation.method,
        )
        .join(DocumentLine, LineAllocation.document_line_id == DocumentLine.id)
        .join(Document, DocumentLine.document_id == Document.id)
    ):
        y = int(y)
        name = names.get(center, "?")
        rows[y].append(f"{direction}|{fic_id}|{position}|{name}|{amount}|{method}")
        totals[y]["revenue" if direction == Direction.ISSUED else "cost"] += amount

    # Lines without any share: still to assign, or overheads.
    has_quota = (
        select(LineAllocation.id).where(LineAllocation.document_line_id == DocumentLine.id).exists()
    )
    for y, direction, amount in db.execute(
        select(year, Document.direction, func.sum(DocumentLine.net_amount))
        .join(Document, DocumentLine.document_id == Document.id)
        .where(~has_quota)
        .group_by(year, Document.direction)
    ):
        side = "revenue" if direction == Direction.ISSUED else "cost"
        totals[int(y)][f"unassigned_{side}"] += amount

    result = []
    for y in sorted(counts):
        digest = hashlib.sha256("\n".join(sorted(rows[y])).encode()).hexdigest()[:16]
        t = totals[y]
        result.append(
            YearPrint(
                year=y,
                documents=counts[y][0],
                lines=counts[y][1],
                revenue=t["revenue"],
                cost=t["cost"],
                unassigned_revenue=t["unassigned_revenue"],
                unassigned_cost=t["unassigned_cost"],
                digest=digest,
            )
        )
    return result
