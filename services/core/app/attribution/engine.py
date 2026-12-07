"""The attribution engine: every invoice line goes to one or more centers
(ADR-0007).

It follows the rules validated against the manual analysis that came before
this project, in order of reliability:

1. **Manual choice** for the document: wins over everything.
2. **Keywords in the line**: if the description names a center, the line goes
   to that center. Short words (under 6 letters, no spaces) must be whole
   words, long ones can be a piece of text. Between two nested keywords the
   longest wins ("gran valmora" does not also trigger "valmora"). If the line
   names several centers, the amount is split in equal parts.
3. **Lines without a center in a document that has recognised ones**: they
   follow the proportion of the recognised lines. If no line names a center but
   the document heading does, the heading wins.
4. **Referenced invoice**: a reversal or a deposit refund that says "rif.
   fattura 210 del 03/09/2025" goes where that invoice went.
5. **FIC category**, except for suppliers marked "always overheads": for them
   the rule wins.
6. **Counterparty rule**: the customer or supplier has a saved center (a
   remembered manual assignment), or it is the supplier linked to the center.
   It does not apply to counterparties with lines in several centers in the
   same year: an "always this center" rule would be wrong there, so the
   document is left for a manual decision.
7. Otherwise the document stays **unassigned**.

Along with the centers, every line gets its kind, period and sector (lines.py).
"""

import re
from collections import defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field, replace
from decimal import Decimal

from sqlalchemy import delete, event, extract, select
from sqlalchemy.orm import ORMExecuteState, Session, selectinload

from app.attribution import lines as text_rules
from app.attribution.models import (
    CategoryRule,
    CounterpartyRule,
    CounterpartySector,
    DocumentAssignment,
    LineAllocation,
    Method,
    Sector,
)
from app.contracts.models import ShoppingCenter
from app.fic.models import Direction, Document, DocumentLine

CENT = Decimal("0.01")
SHORT_KEYWORD = 6

# "rif fattura n 210 del 03.09.2025", "STORNO TOTALE FT N 305 DEL 06/11/2025",
# "fattura n 63/2025 del 01/04/2025", "fattura di saldo n° 309 del 10.11.2025".
REFERENCE = re.compile(
    r"\b(?:fattura|ft)\b(?:\s+di\s+(?:saldo|acconto))?[^0-9]{0,8}(\d{1,5})(?:/(\d{4}))?"
    r"(?:\s+del\s+\d{1,2}[./]\d{1,2}[./](\d{2,4}))?"
)

Lookup = Callable[[Document, str, int], Document | None]


@dataclass
class Rules:
    keywords: list[tuple[int, str]]  # (center, keyword)
    # counterparty -> center; None means overheads
    counterparty: dict[int, int | None]
    # document -> center; None means overheads
    manual: dict[int, int | None]
    sectors: list[tuple[int, str]] = field(default_factory=list)  # (sector, word)
    operator_sector: dict[int, int] = field(default_factory=dict)  # counterparty -> sector
    multi_center: set[int] = field(default_factory=set)  # counterparties in several centers
    # FIC category -> center (None: the category does not point to a center)
    category: dict[str, int | None] = field(default_factory=dict)
    # (counterparty, year) -> center: rules valid for a single year
    counterparty_year: dict[tuple[int, int], int | None] = field(default_factory=dict)
    find_document: Lookup | None = None
    # center -> name: the order of the centers when a line is split. Leftover
    # cents go to the last one alphabetically, the same in every database (ids
    # differ between environments, names do not).
    center_names: dict[int, str] = field(default_factory=dict)

    def ordered(self, centers: Iterable[int]) -> list[int]:
        return sorted(centers, key=lambda c: (self.center_names.get(c, "").casefold(), c))

    def party_rule(self, party: int | None, year: int) -> tuple[bool, int | None]:
        """Is there a rule for the counterparty in that year? And which center
        (None means overheads). The yearly rule wins over the general one.
        """
        if party is None:
            return False, None
        if (party, year) in self.counterparty_year:
            return True, self.counterparty_year[(party, year)]
        if party in self.counterparty:
            return True, self.counterparty[party]
        return False, None


# Rules read during this database session (one per request): the dashboard asks
# for them for the period and for the comparison, and with a remote database
# every read costs time. They are dropped on every flush (see below), so
# whoever edits them and then recomputes reads the new ones.
_RULES_KEY = "attribution_rules"


@event.listens_for(Session, "after_flush")
@event.listens_for(Session, "after_commit")
@event.listens_for(Session, "after_rollback")
def _forget_rules(session: Session, *_args: object) -> None:
    session.info.pop(_RULES_KEY, None)


@event.listens_for(Session, "do_orm_execute")
def _forget_rules_on_write(state: ORMExecuteState) -> None:
    # Hand-written delete(...) and update(...) statements do not go through
    # flush.
    if not state.is_select:
        state.session.info.pop(_RULES_KEY, None)


def load_rules(db: Session) -> Rules:
    cached = db.info.get(_RULES_KEY)
    if cached is None:
        cached = db.info[_RULES_KEY] = _read_rules(db)
    # A copy: recompute() adds its own fields (multi_center, find_document)
    # that must not stick around for the next caller.
    return replace(cached)


def _read_rules(db: Session) -> Rules:
    keywords = []
    counterparty: dict[int, int | None] = {}
    center_names: dict[int, str] = {}
    for center in db.scalars(select(ShoppingCenter)).all():
        keywords += [(center.id, word) for word in split_keywords(center.keywords)]
        center_names[center.id] = center.name
        if center.supplier_id:
            counterparty[center.supplier_id] = center.id
    # Rules saved by hand count more than the supplier linked to the center.
    counterparty_year: dict[tuple[int, int], int | None] = {}
    for rule in db.scalars(select(CounterpartyRule)).all():
        if rule.year is None:
            counterparty[rule.counterparty_id] = rule.shopping_center_id
        else:
            counterparty_year[(rule.counterparty_id, rule.year)] = rule.shopping_center_id
    manual = {a.document_id: a.shopping_center_id for a in db.scalars(select(DocumentAssignment))}
    sectors = [
        (sector.id, word)
        for sector in db.scalars(select(Sector)).all()
        for word in split_keywords(sector.keywords)
    ]
    operator_sector = dict(
        db.execute(select(CounterpartySector.counterparty_id, CounterpartySector.sector_id)).all()
    )
    category = dict(
        db.execute(select(CategoryRule.category, CategoryRule.shopping_center_id)).all()
    )
    return Rules(
        keywords=keywords,
        counterparty=counterparty,
        counterparty_year=counterparty_year,
        manual=manual,
        sectors=sectors,
        operator_sector=operator_sector,
        category=category,
        center_names=center_names,
    )


def split_keywords(value: str) -> list[str]:
    return [word.strip().lower() for word in value.split("|") if word.strip()]


def match_keywords(text: str, keywords: list[tuple[int, str]]) -> dict[int, str]:
    """The ids named in a text, each with the longest word that found it."""
    text = " ".join(text.lower().split())
    hits = []
    for item_id, word in keywords:
        if len(word) < SHORT_KEYWORD and " " not in word:
            # Whole word: "vela" must not fire inside "velette".
            found = re.search(rf"\b{re.escape(word)}\b", text) is not None
        else:
            # Long words may end glued to something else ("lucerna2024") but
            # must start at the beginning of a word, or right after a glued
            # "CC" ("CCLucerna" in contract codes): "porto" must not fire
            # inside "trasporto".
            found = re.search(rf"(?:(?<!\w)|(?<=\bcc)){re.escape(word)}", text) is not None
        if found:
            hits.append((item_id, word))
    # The longest word wins: a word contained in another match (of another
    # center) does not count.
    result: dict[int, str] = {}
    for item_id, word in hits:
        if any(other != item_id and word != longer and word in longer for other, longer in hits):
            continue
        if len(word) > len(result.get(item_id, "")):
            result[item_id] = word
    return result


def match_centers(text: str, keywords: list[tuple[int, str]]) -> set[int]:
    """The centers named in a text, following the keyword rules."""
    return set(match_keywords(text, keywords))


def classify(line: DocumentLine, document: Document, rules: Rules) -> None:
    """Kind of item, period, Christmas and sector of a line."""
    text = line.description
    line.kind = text_rules.line_kind(text)
    period = text_rules.parse_period(text, document.document_date)
    line.period_start, line.period_end = period or (None, None)
    line.christmas = text_rules.mentions_christmas(text) or (
        period is not None and text_rules.is_christmas_period(*period)
    )
    line.sector_id, line.brand = None, None
    if document.direction != Direction.ISSUED:
        return
    found = match_keywords(text, rules.sectors)
    if len(found) == 1:
        # The brand written in the line decides, even if the operator has
        # others.
        line.sector_id, line.brand = next(iter(found.items()))
    elif not found:
        # No known brand: use the sector chosen for the operator.
        line.sector_id = rules.operator_sector.get(document.counterparty_id or 0)
    # Two brands of different sectors in the same line: better to leave it
    # empty and show it among the lines to fix than to guess.


def allocate(
    document: Document, rules: Rules, follow_references: bool = True
) -> list[tuple[DocumentLine, int, Decimal, Method]]:
    """The shares (line, center, amount, method) of a document."""
    lines = document.lines
    if document.id in rules.manual:
        manual = rules.manual[document.id]
        # Manual "overheads" choice: no center, and nothing to assign.
        if manual is None:
            return []
        return [(line, manual, line.net_amount, Method.MANUAL) for line in lines]

    matched: dict[int, set[int]] = {}
    for line in lines:
        centers = match_centers(line.description, rules.keywords)
        if centers:
            matched[line.id] = centers

    result: list[tuple[DocumentLine, int, Decimal, Method]] = []
    if matched:
        per_center: dict[int, Decimal] = defaultdict(Decimal)
        for line in lines:
            if line.id in matched:
                for center, share in zip(
                    rules.ordered(matched[line.id]),
                    split(line.net_amount, len(matched[line.id])),
                    strict=True,
                ):
                    result.append((line, center, share, Method.KEYWORD))
                    per_center[center] += share
        for line in lines:
            if line.id in matched:
                continue
            # A deposit refund next to the rent: it goes where that deposit
            # went, not in proportion to the other lines.
            cited = cited_centers(line, document, rules) if follow_references else {}
            if cited:
                for center, share in proportional(line.net_amount, cited, rules):
                    result.append((line, center, share, Method.REFERENCE))
            else:
                for center, share in proportional(line.net_amount, per_center, rules):
                    result.append((line, center, share, Method.DOCUMENT))
        return result

    # No line names a center, but the document heading does: some landlords
    # only write it there ("EMISSIONE FATTURE Gallerie <center name>"). If the
    # heading on FIC says nothing, use the e-invoice text: full descriptions,
    # contract code.
    heading = match_centers(document.description or "", rules.keywords) or match_centers(
        document.einvoice_text or "", rules.keywords
    )
    if heading:
        return [
            (line, center, share, Method.KEYWORD)
            for line in lines
            for center, share in zip(
                rules.ordered(heading), split(line.net_amount, len(heading)), strict=True
            )
        ]

    if follow_references:
        weights: dict[int, Decimal] = {}
        for line in lines:
            weights = cited_centers(line, document, rules)
            if weights:
                break
        if weights:
            return [
                (line, center, share, Method.REFERENCE)
                for line in lines
                for center, share in proportional(line.net_amount, weights, rules)
            ]

    # A supplier marked "always overheads" counts more than the FIC category:
    # the category is typed by eye invoice by invoice, the rule is a deliberate
    # choice (a rented warehouse, for example).
    counterparty_id = document.counterparty_id or 0
    has_rule, rule_center = rules.party_rule(counterparty_id, _year(document))
    if has_rule and rule_center is None:
        return []

    # Last thing written on the document: the category typed by hand on FIC
    # ("locazione lucerna"). It counts less than the invoice text, which
    # always decides.
    center = category_center(document.category, rules)
    if center:
        return [(line, center, line.net_amount, Method.CATEGORY) for line in lines]

    center = rule_center
    if center and counterparty_id not in rules.multi_center:
        return [(line, center, line.net_amount, Method.COUNTERPARTY) for line in lines]
    return []


OVERHEAD_LABEL = "Spese generali"


def is_overhead(document: Document, rules: Rules) -> bool:
    """Overheads: a manual choice for the document, or a supplier rule without
    a center. They belong to no center and do not need assigning.
    """
    if document.id in rules.manual:
        return rules.manual[document.id] is None
    party = document.counterparty_id
    has_rule, center = rules.party_rule(party, _year(document))
    return has_rule and center is None


def category_key(category: str | None) -> str:
    return " ".join((category or "").lower().split())


def category_center(category: str | None, rules: Rules) -> int | None:
    """The center of a FIC category: the one picked on the FIC categories page,
    otherwise the only center the category names. "locazione valmora" names two
    centers and is worth nothing without a choice.
    """
    key = category_key(category)
    if not key:
        return None
    if key in rules.category:
        return rules.category[key]
    found = match_centers(key, rules.keywords)
    return next(iter(found)) if len(found) == 1 else None


def cited_centers(line: DocumentLine, document: Document, rules: Rules) -> dict[int, Decimal]:
    """The centers of the invoice referenced in the line (reversals, deposit refunds)."""
    match = REFERENCE.search(line.description.lower())
    if not match or rules.find_document is None:
        return {}
    number, slash_year, date_year = match.groups()
    year = int(slash_year or date_year or document.document_date.year)
    year = year + 2000 if year < 100 else year
    cited = rules.find_document(document, number, year)
    if cited is None or cited.id == document.id:
        return {}
    weights: dict[int, Decimal] = defaultdict(Decimal)
    for _, center, amount, _ in allocate(cited, rules, follow_references=False):
        weights[center] += abs(amount)
    return weights


def split(amount: Decimal, parts: int) -> list[Decimal]:
    """Split in equal parts; the leftover cents go to the last part, so the sum is always exact."""
    share = (amount / parts).quantize(CENT)
    return [share] * (parts - 1) + [amount - share * (parts - 1)]


def proportional(
    amount: Decimal, weights: dict[int, Decimal], rules: Rules
) -> list[tuple[int, Decimal]]:
    """Split in proportion to the weights; the leftover cents go to the last
    center in alphabetical order.
    """
    centers = rules.ordered(weights)
    total = sum(weights.values())
    if total == 0:
        return list(zip(centers, split(amount, len(centers)), strict=True))
    shares = [(amount * weights[c] / total).quantize(CENT) for c in centers[:-1]]
    return list(zip(centers, shares + [amount - sum(shares)], strict=True))


def multi_center_counterparties(documents: list[Document], rules: Rules) -> set[int]:
    """Counterparties with lines in more than one center."""
    centers: dict[int, set[int]] = defaultdict(set)
    for document in documents:
        if not document.counterparty_id:
            continue
        texts = [line.description for line in document.lines] + [
            document.description or "",
            document.einvoice_text or "",
        ]
        for text in texts:
            centers[document.counterparty_id] |= match_centers(text, rules.keywords)
    return {party for party, found in centers.items() if len(found) > 1}


def in_many_centers(db: Session, counterparty_id: int, year: int) -> bool:
    """True if the counterparty has lines in several centers that year."""
    documents = db.scalars(
        select(Document)
        .options(selectinload(Document.lines))
        .where(
            Document.counterparty_id == counterparty_id,
            extract("year", Document.document_date) == year,
        )
    ).all()
    return counterparty_id in multi_center_counterparties(list(documents), load_rules(db))


def document_finder(db: Session) -> Lookup:
    """Find an invoice by number and year, among those of the same counterparty."""

    def find(document: Document, number: str, year: int) -> Document | None:
        return db.scalars(
            select(Document)
            .options(selectinload(Document.lines))
            .where(
                Document.direction == document.direction,
                Document.counterparty_id == document.counterparty_id,
                Document.number == number,
                extract("year", Document.document_date) == year,
            )
        ).first()

    return find


def recompute(db: Session, year: int | None = None) -> int:
    """Recompute from scratch the shares and the line reading of the documents
    (of one year, or all of them). Returns how many documents are still
    unassigned.
    """
    documents_query = select(Document).options(selectinload(Document.lines))
    if year is not None:
        documents_query = documents_query.where(extract("year", Document.document_date) == year)
    documents = db.scalars(documents_query).all()
    if not documents:
        return 0

    line_ids = [line.id for doc in documents for line in doc.lines]
    db.execute(delete(LineAllocation).where(LineAllocation.document_line_id.in_(line_ids)))
    rules = load_rules(db)
    rules.multi_center = multi_center_counterparties(list(documents), rules)
    rules.find_document = document_finder(db)
    unassigned = 0
    for document in documents:
        for line in document.lines:
            classify(line, document, rules)
        quotas = allocate(document, rules)
        if not quotas and document.lines:
            unassigned += 1
        db.add_all(
            LineAllocation(
                document_line_id=line.id, shopping_center_id=center, amount=amount, method=method
            )
            for line, center, amount, method in quotas
        )
    db.flush()
    return unassigned


def _year(document: Document) -> int:
    # In tests some documents have no date: no yearly rule applies.
    return document.document_date.year if document.document_date else 0
