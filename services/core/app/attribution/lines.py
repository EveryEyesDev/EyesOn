"""What an invoice line says: which kind of item it is, which period it covers,
whether it is Christmas.

Pure functions, no database: they take the line text and the document date. The
rules come from reading two years of real invoices one by one.
"""

import calendar
import re
from datetime import date, timedelta
from enum import StrEnum


class LineKind(StrEnum):
    # The rent of the space, with deposits, balances, discounts and refunds:
    # the only item that enters the margins of centers, operators and sectors.
    CANONE = "canone"
    # Costs paid in advance and passed on to the operator or by the center:
    # registration tax, stamp duty, local fees, gazebos. Pass-through items,
    # kept apart.
    RIADDEBITO = "riaddebito"
    # Staffing, set-up, security, rentals: work done, not space.
    SERVIZIO = "servizio"
    # Fees, brokerage, commissions.
    FEE = "fee"
    # Everything else: proformas recalled at zero, technical lines, office
    # costs.
    ALTRO = "altro"


# For each kind, the words that recognise it. The kind whose word comes first
# in the line wins: the line almost always starts with the FIC product name
# ("LOCAZIONE EXPO TEMPORANEA", "SPESE DA NOI SOSTENUTE", "PRESIDIO"...) and
# the rest of the description must not change its meaning ("Locazione ... stand
# espositivo" is still rent, "Spese ... contratto di locazione" is still a
# recharge).
KIND_WORDS: dict[LineKind, str] = {
    LineKind.FEE: (
        r"\bfee\b|mediazione|provvigion|segnalazione|ricerca location|"
        r"commercializzazione"
    ),
    LineKind.RIADDEBITO: (
        r"spese da noi|riaddebit|rimborso imposta|imposta|\bbollo|\bbolli\b|"
        r"tosap|oneri|recupero spese|tariffa rifiuti|registrazione|spese varie|"
        r"spese di segreteria|gazebo"
    ),
    LineKind.SERVIZIO: (
        r"presidi|portierat|vigilanz|guardian|sorveglianz|montaggio|smontaggio|"
        r"allestiment|noleggio|pulizia|sgombero|grafich|\d+ ore\b|ore ordinarie"
    ),
    LineKind.CANONE: (
        r"locaz|affitto|concess|conc\. spazio|corrispettivo|canone|"
        r"acconto|saldo|indennit|indennizzo|precarious rent|spazio espositivo|"
        r"esposizione|compensi spazi|istat|storno|sconto"
    ),
}
_KIND_PATTERNS = {kind: re.compile(words) for kind, words in KIND_WORDS.items()}


def line_kind(text: str) -> LineKind:
    text = normalize(text)
    found = [
        (match.start(), kind)
        for kind, pattern in _KIND_PATTERNS.items()
        if (match := pattern.search(text))
    ]
    return min(found)[1] if found else LineKind.ALTRO


MONTHS = {
    name: number
    for number, name in enumerate(
        [
            "gennaio",
            "febbraio",
            "marzo",
            "aprile",
            "maggio",
            "giugno",
            "luglio",
            "agosto",
            "settembre",
            "ottobre",
            "novembre",
            "dicembre",
        ],
        start=1,
    )
}
_MONTH = "|".join(MONTHS)
_DATE = r"(\d{1,2})[/.-](\d{1,2})(?:[/.-](\d{2,4}))?"
# "dal 05/01/2026 al 01/02/2026", "30.12.2024 AL 02.02.2025", "01-01-2025 -
# 31-01-2025", "01-07-25/30-09-25", "29/11/2025 e 30/11/2025", "dal 27.04 al
# 17.05" (year implied).
_RANGE = re.compile(rf"{_DATE}\s*(?:al|a|-|e|/)\s*{_DATE}")
# "periodo GENNAIO 2026", "gennaio-febbraio-marzo-aprile 2026".
_MONTHS_SPAN = re.compile(rf"((?:(?:{_MONTH})\s*[-,e/]?\s*)+)(\d{{4}})?")
# "periodo 9-10-11", "periodo 28-29-30 novembre": loose days.
_DAYS = re.compile(rf"periodo\s+((?:\d{{1,2}}\s*-\s*)+\d{{1,2}})(?!\s*[/.]\d)(?:\s+({_MONTH}))?")

# Beyond this, a period of "a year and a bit" is almost always a typo in the
# year (11.04.2025 to 03.05.2026 for three weeks of 2026).
LONGEST_PERIOD_DAYS = 370


def normalize(text: str) -> str:
    return " ".join(text.lower().split())


def parse_period(text: str, document_date: date) -> tuple[date, date] | None:
    """The period covered by the line, from the start of the first date to the
    end of the last. None if the line does not mention one.
    """
    text = normalize(text)
    # Full dates first, then loose days ("28-29-30 novembre" is not the whole
    # of November), and month names last.
    periods = [p for p in _ranges(text, document_date) if p]
    if not periods:
        periods = _loose_days(text, document_date) or _month_spans(text, document_date)
    if not periods:
        return None
    return min(p[0] for p in periods), max(p[1] for p in periods)


def _year(raw: str | None, fallback: int) -> int:
    if not raw:
        return fallback
    value = int(raw)
    return value + 2000 if value < 100 else value


def _ranges(text: str, document_date: date) -> list[tuple[date, date] | None]:
    result: list[tuple[date, date] | None] = []
    for match in _RANGE.finditer(text):
        d1, m1, y1, d2, m2, y2 = match.groups()
        end_year = _year(y2, document_date.year)
        try:
            start = date(_year(y1, end_year), int(m1), int(d1))
            end = date(end_year, int(m2), int(d2))
        except ValueError:
            result.append(None)
            continue
        if end < start and not y1:
            # "dal 15.12 al 10.01": the start belongs to the previous year.
            start = start.replace(year=start.year - 1)
        if (end - start).days > LONGEST_PERIOD_DAYS:
            fixed = _same_year(start, end.year)
            if fixed and fixed <= end:
                start = fixed
        result.append((start, end) if start <= end else None)
    return result


def _same_year(day: date, year: int) -> date | None:
    try:
        return day.replace(year=year)
    except ValueError:  # February 29
        return None


def _month_spans(text: str, document_date: date) -> list[tuple[date, date]]:
    result = []
    for match in _MONTHS_SPAN.finditer(text):
        names = re.findall(_MONTH, match.group(1))
        if not names:
            continue
        year = _year(match.group(2), document_date.year)
        first, last = MONTHS[names[0]], MONTHS[names[-1]]
        start_year = year - 1 if first > last else year
        result.append(
            (
                date(start_year, first, 1),
                date(year, last, calendar.monthrange(year, last)[1]),
            )
        )
    return result


def _loose_days(text: str, document_date: date) -> list[tuple[date, date]]:
    match = _DAYS.search(text)
    if not match:
        return []
    days = [int(d) for d in re.findall(r"\d+", match.group(1))]
    month = MONTHS[match.group(2)] if match.group(2) else document_date.month
    try:
        return [
            (
                date(document_date.year, month, min(days)),
                date(document_date.year, month, max(days)),
            )
        ]
    except ValueError:
        return []


_CHRISTMAS = re.compile(r"natal|casett|villaggio di natale|mercatin")


def mentions_christmas(text: str) -> bool:
    return _CHRISTMAS.search(normalize(text)) is not None


def is_christmas_period(start: date, end: date) -> bool:
    """A Christmas market period: starts in October or later, ends by January
    and includes Christmas.
    """
    christmas = date(start.year, 12, 25)
    return start.month >= 10 and christmas <= end and end <= date(start.year + 1, 1, 31)


def merge(periods: list[tuple[date, date]], gap_days: int = 7) -> list[tuple[date, date]]:
    """Merge periods that touch or overlap. A one-week gap between two monthly
    invoices does not break the presence in the center.
    """
    merged: list[tuple[date, date]] = []
    for start, end in sorted(periods):
        if merged and start <= merged[-1][1] + timedelta(days=gap_days):
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return merged
