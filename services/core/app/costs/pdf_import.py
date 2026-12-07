"""Reading payslips and F24 tax forms from PDF files (ADR-0022).

The PDF is read here, on the server, and never stored: only the cost name,
amount, month and a fingerprint (to avoid importing it twice) remain.

What becomes a cost, without counting anything twice:

- **Payslip** (Zucchetti "Libro unico", one or more people): the **net pay of
  the month**, that is the transfer the person receives. Withholdings (income
  tax, employee contributions) are not here: the company pays them with the
  F24.
- **F24**: the **final balance**, that is what really leaves the account
  (withholdings, social security contributions including the employer's share,
  regional surcharges), already net of offset credits. A form over several
  pages is summed.

Net pay + F24 = what staff really costs in that month. The severance pay
accrual (TFR) is shown but not counted: it is paid when the employment ends.

The cost month is the accrual month: the payslip month and, for the F24 due on
the 16th, the month before (October withholdings are paid on November 16). The
last day of the month is the cost date.
"""

import calendar
import hashlib
import io
import logging
import re
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal

from pypdf import PdfReader

MAX_PAGES = 200

MONTHS = [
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
]

# Payslip: Italian-style amounts, "1.018,54".
IT_AMOUNT = r"\d{1,3}(?:\.\d{3})*,\d{2}"
PERIOD = re.compile(r"\b(" + "|".join(MONTHS) + r")\s+(20\d{2})\b", re.IGNORECASE)
# Employee code, surname and name, tax code (with the omocodia letters).
EMPLOYEE = re.compile(
    r"^(\d{3,10})\s+(.+?)\s+"
    r"([A-Z]{6}[0-9LMNPQRSTUV]{2}[A-Z][0-9LMNPQRSTUV]{2}[A-Z][0-9LMNPQRSTUV]{3}[A-Z])$"
)
NET = re.compile(rf"^({IT_AMOUNT})\s*€$")
TFR = re.compile(rf"Quota T\.F\.R\.\s+({IT_AMOUNT})")

# F24: euros and cents separated by a space, "1.234 56".
F24_AMOUNT = r"\d{1,3}(?:\.\d{3})* \d{2}"
# The balance of a section: "500 00 50 00 + 450 00" (debit, credit, balance).
SECTION = re.compile(rf"^(?:{F24_AMOUNT} )*([+-]) ({F24_AMOUNT})$")
FINAL = re.compile(rf"^({F24_AMOUNT})$")
SPACED_DATE = re.compile(r"^(\d) (\d) (\d) (\d) (\d) (\d) (\d) (\d)$")
DUE = re.compile(r"Scadenza\s+(\d{2})/(\d{2})/(\d{4})")
# The taxpayer's tax code, one digit per box.
TAXPAYER = re.compile(r"^((?:[0-9A-Z] ){10}[0-9A-Z]|(?:[0-9A-Z] ){15}[0-9A-Z])$")
# Which section a balance belongs to: the first line after it says so.
SECTIONS = [
    (re.compile(r"^\d{4} \d{4} \d{4} "), "Erario"),
    (re.compile(r"^\d \d \d{4} \d{4} \d{4} "), "Regioni"),
    (re.compile(r"^[A-Z] \d \d \d \d{4} "), "Tributi locali"),
    (re.compile(r"^\d{4} [A-Z0-9]{2,5} "), "INPS"),
]


class ReadError(Exception):
    """The PDF cannot be read, or it is neither a payslip nor an F24."""


@dataclass
class Detail:
    label: str
    amount: Decimal


@dataclass
class Proposal:
    """A cost to propose: a payslip (one person) or an F24."""

    kind: str  # "busta_paga" | "f24"
    key: str
    month: date  # first day of the accrual month
    amount: Decimal
    description: str
    person: str | None = None
    due_date: date | None = None
    details: list[Detail] = field(default_factory=list)

    @property
    def cost_date(self) -> date:
        return month_end(self.month)

    @property
    def month_label(self) -> str:
        return f"{MONTHS[self.month.month - 1]} {self.month.year}"

    @property
    def same_month_prefix(self) -> str:
        """The fingerprint without the amount: same person (or taxpayer) and month."""
        return self.key.rsplit(":", 1)[0] + ":"

    def notes(self) -> str:
        source = "busta paga" if self.kind == "busta_paga" else "F24"
        parts = [f"Da {source} di {self.month_label}"]
        if self.due_date:
            parts.append(f"scadenza {self.due_date:%d/%m/%Y}")
        parts += [f"{d.label} {euro_it(d.amount)}" for d in self.details]
        return " · ".join(parts)


def month_end(month: date) -> date:
    return month.replace(day=calendar.monthrange(month.year, month.month)[1])


def euro_it(amount: Decimal) -> str:
    text = f"{amount:,.2f}".replace(",", "_").replace(".", ",").replace("_", ".")
    return f"{text} €"


def _decimal(text: str) -> Decimal:
    """'1.018,54' and '1.018 54' become Decimal('1018.54')."""
    digits = text.replace(".", "").replace(",", " ")
    euros, cents = digits.rsplit(" ", 1)
    return Decimal(f"{euros}.{cents}")


def _fingerprint(*parts: str) -> str:
    """A fingerprint that cannot be reversed: the tax code is never stored."""
    return hashlib.sha256("|".join(parts).encode()).hexdigest()[:16]


def pages(raw: bytes) -> list[str]:
    if not raw.startswith(b"%PDF-"):
        raise ReadError("Il file non è un PDF")
    # pypdf logs a warning for every format detail: not useful here.
    logging.getLogger("pypdf").setLevel(logging.ERROR)
    try:
        reader = PdfReader(io.BytesIO(raw))
        if reader.is_encrypted:
            raise ReadError("Il PDF è protetto da password: esportalo senza")
        if len(reader.pages) > MAX_PAGES:
            raise ReadError(f"Il PDF ha più di {MAX_PAGES} pagine")
        return [page.extract_text() or "" for page in reader.pages]
    except ReadError:
        raise
    except Exception as error:  # a broken PDF can make pypdf fail in many ways
        raise ReadError("Il PDF non si riesce a leggere") from error


def read(raw: bytes) -> list[Proposal]:
    """The payslips or the F24 in the PDF, in the order they appear."""
    texts = pages(raw)
    if any("F24" in text and "MODELLO DI PAGAMENTO" in text for text in texts):
        return [_f24(texts)]
    found = _payslips(texts)
    if not found:
        raise ReadError(
            "Non riconosco il file: carica una busta paga (Libro unico) o un modello F24 in PDF"
        )
    return found


def _lines(text: str) -> list[str]:
    return [" ".join(line.split()) for line in text.splitlines() if line.strip()]


def _payslips(texts: list[str]) -> list[Proposal]:
    # One person can span several pages: the net pay is on the last one.
    found: dict[tuple[str, date], dict] = {}
    for text in texts:
        lines = _lines(text)
        period = next((m for line in lines if (m := PERIOD.search(line))), None)
        person = next((m for line in lines if (m := EMPLOYEE.match(line))), None)
        if period is None or person is None:
            continue
        month = date(int(period.group(2)), MONTHS.index(period.group(1).lower()) + 1, 1)
        item = found.setdefault(
            (person.group(3), month), {"name": person.group(2), "net": None, "tfr": None}
        )
        for line in lines:
            if item["net"] is None and (m := NET.match(line)):
                item["net"] = _decimal(m.group(1))
            if item["tfr"] is None and (m := TFR.search(line)):
                item["tfr"] = _decimal(m.group(1))

    proposals = []
    for (tax_code, month), item in found.items():
        name = item["name"].title()
        if item["net"] is None:
            raise ReadError(f"Non trovo il netto del mese nella busta paga di {name}")
        details = [Detail("netto del mese", item["net"])]
        if item["tfr"] is not None:
            details.append(Detail("quota TFR (non inclusa)", item["tfr"]))
        proposals.append(
            Proposal(
                kind="busta_paga",
                key=f"busta:{_fingerprint(tax_code)}:{month:%Y-%m}:{item['net']}",
                month=month,
                amount=item["net"],
                description=f"Stipendio {name}",
                person=name,
                details=details,
            )
        )
    return proposals


def _f24(texts: list[str]) -> Proposal:
    due: date | None = None
    taxpayer = ""
    sections: dict[str, Decimal] = {}
    total = Decimal(0)
    for text in texts:
        lines = _lines(text)
        page_sections = Decimal(0)
        page_final: Decimal | None = None
        for i, line in enumerate(lines):
            if due is None and (m := DUE.search(line)):
                due = date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
            if not taxpayer and (m := TAXPAYER.match(line)):
                taxpayer = m.group(1).replace(" ", "")
            if m := SECTION.match(line):
                value = _decimal(m.group(2)) * (-1 if m.group(1) == "-" else 1)
                following = lines[i + 1] if i + 1 < len(lines) else ""
                label = next((name for rx, name in SECTIONS if rx.match(following)), "Altri enti")
                sections[label] = sections.get(label, Decimal(0)) + value
                page_sections += value
            if (m := SPACED_DATE.match(line)) and i > 0:
                if final := FINAL.match(lines[i - 1]):
                    page_final = _decimal(final.group(1))
                if due is None:
                    d = m.groups()
                    due = date(int("".join(d[4:])), int("".join(d[2:4])), int("".join(d[:2])))
        if page_final is not None and page_final != page_sections:
            raise ReadError("I totali dell'F24 non tornano: controlla il file")
        total += page_sections
    if due is None:
        raise ReadError("Non trovo la scadenza dell'F24")
    if total <= 0:
        raise ReadError("L'F24 è a saldo zero: non c'è niente da pagare")
    # The month's withholdings are paid on the 16th of the following month.
    month = (date(due.year, due.month, 1) - timedelta(days=1)).replace(day=1)
    return Proposal(
        kind="f24",
        key=f"f24:{_fingerprint(taxpayer)}:{due:%Y-%m-%d}:{total}",
        month=month,
        amount=total,
        description="F24 ritenute e contributi",
        due_date=due,
        details=[Detail(label, value) for label, value in sections.items() if value],
    )
