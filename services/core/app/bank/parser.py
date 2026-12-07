"""Reading the CSV of movements exported from online banking (ADR-0009).

Every bank exports a little differently, so the reader adapts:
- encoding: UTF-8 (with or without BOM) or Windows-1252, the most common in
  Italy;
- separator: ";" (the most common with Italian banks), "," or tab;
- header: searched for in the first rows (some banks put account holder, IBAN,
  balance... first);
- amount: a single signed column, or two debit/credit columns (or out/in);
- Italian numbers ("1.234,56") or English ones ("1234.56");
- dates dd/mm/yyyy, dd/mm/yy, dd-mm-yyyy or yyyy-mm-dd.
"""

import csv
import io
import re
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

MAX_ROWS = 20000

DATE_HEADERS = ("data contabile", "data operazione", "data registrazione", "data")
AMOUNT_HEADERS = ("importo", "importo eur", "importo (eur)", "ammontare")
DEBIT_HEADERS = ("dare", "uscite", "addebiti", "addebito")
CREDIT_HEADERS = ("avere", "entrate", "accrediti", "accredito")
DESCRIPTION_HEADERS = (
    "descrizione operazione",
    "descrizione",
    "causale",
    "dettagli",
    "motivazione",
)


class StatementError(Exception):
    """The file cannot be read: the message explains why."""


@dataclass
class ParsedMovement:
    booking_date: date
    amount: Decimal
    description: str


def decode(raw: bytes) -> str:
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return raw.decode("cp1252", errors="replace")


def parse(raw: bytes) -> list[ParsedMovement]:
    text = decode(raw)
    lines = text.splitlines()
    header_index, delimiter = _find_header(lines)
    reader = csv.reader(io.StringIO("\n".join(lines[header_index:])), delimiter=delimiter)
    header = [cell.strip().lower() for cell in next(reader)]

    date_col = _column(header, DATE_HEADERS)
    description_col = _column(header, DESCRIPTION_HEADERS)
    amount_col = _column(header, AMOUNT_HEADERS, required=False)
    debit_col = _column(header, DEBIT_HEADERS, required=False)
    credit_col = _column(header, CREDIT_HEADERS, required=False)
    if amount_col is None and (debit_col is None or credit_col is None):
        raise StatementError("Non trovo la colonna dell'importo (o le colonne dare e avere)")

    movements = []
    for row in reader:
        if not any(cell.strip() for cell in row):
            continue
        if len(movements) >= MAX_ROWS:
            raise StatementError(f"Il file supera le {MAX_ROWS} righe: dividilo in più parti")
        try:
            booking_date = _date(row[date_col])
            if amount_col is not None:
                amount = _amount(row[amount_col])
            else:
                amount = _amount(row[credit_col] or "0") - abs(_amount(row[debit_col] or "0"))
        except (IndexError, ValueError, InvalidOperation):
            # Summary or balance rows at the bottom of the file: skipped.
            continue
        if amount == 0:
            continue
        description = " ".join(row[description_col].split()) if description_col < len(row) else ""
        movements.append(ParsedMovement(booking_date, amount, description[:2000]))

    if not movements:
        raise StatementError("Nel file non ho trovato nessun movimento")
    return movements


def _find_header(lines: list[str]) -> tuple[int, str]:
    for index, line in enumerate(lines[:30]):
        lower = line.lower()
        if "data" in lower and any(
            word in lower for word in AMOUNT_HEADERS + DEBIT_HEADERS + CREDIT_HEADERS
        ):
            delimiter = max((";", ",", "\t"), key=line.count)
            return index, delimiter
    raise StatementError("Non trovo la riga di intestazione (con le colonne data e importo)")


def _column(header: list[str], names: tuple[str, ...], *, required: bool = True) -> int | None:
    # Exact name first, then a column that contains it (e.g. "Importo in EUR").
    for name in names:
        if name in header:
            return header.index(name)
    for name in names:
        for index, cell in enumerate(header):
            if name in cell:
                return index
    if required:
        raise StatementError(f"Non trovo la colonna '{names[0]}'")
    return None


def _date(value: str) -> date:
    value = value.strip()
    for fmt in ("%d/%m/%Y", "%d/%m/%y", "%d-%m-%Y", "%Y-%m-%d", "%d.%m.%Y"):
        try:
            return datetime.strptime(value, fmt).date()
        except ValueError:
            continue
    raise ValueError(value)


def _amount(value: str) -> Decimal:
    value = re.sub(r"[^\d,.\-+]", "", value.strip())  # drop currency symbols and spaces
    if "," in value and "." in value:
        # The decimal separator is whichever comes last.
        if value.rfind(",") > value.rfind("."):
            value = value.replace(".", "").replace(",", ".")
        else:
            value = value.replace(",", "")
    elif "," in value:
        value = value.replace(",", ".")
    return Decimal(value).quantize(Decimal("0.01"))
