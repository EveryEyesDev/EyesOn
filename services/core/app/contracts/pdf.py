"""The contract PDF, generated from the template (ADR-0024).

The template is text with placeholders written as words in square brackets, for
example "Il sig. [Operatore] prende in affitto..." (no programmer syntax like
double curly braces). Only the placeholders in the list are replaced, with a
plain search and replace; case does not matter.

Why not str.format() or a template engine: the template text is written by a
user. With str.format a template like "{0.__class__...}" can read Python
internals (injection, OWASP A03). With a plain text replacement an unknown
placeholder simply stays as it is.
"""

import re
from datetime import date
from decimal import Decimal
from pathlib import Path

from fpdf import FPDF

from app.contracts.calc import contract_totals, period_amounts
from app.contracts.models import Contract, Pricing

# How each placeholder is written in the text: [Operatore], [Centro
# commerciale]...
LABELS = {
    "operatore": "Operatore",
    "centro_commerciale": "Centro commerciale",
    "citta": "Città",
    "postazione": "Postazione",
    "data_inizio": "Data inizio",
    "data_fine": "Data fine",
    "periodi": "Periodi",
    "totale": "Totale",
    "data_oggi": "Data di oggi",
    # Only in the proforma line: the invoiced period.
    "periodo": "Periodo",
}

# Contract placeholders, with the explanation shown on the templates page.
PLACEHOLDERS = {
    "operatore": "Nome dell'operatore",
    "centro_commerciale": "Nome del Centro Commerciale",
    "citta": "Città del Centro Commerciale",
    "postazione": "Descrizione della postazione",
    "data_inizio": "Data di inizio",
    "data_fine": "Data di fine",
    "periodi": "Elenco dei periodi con settimane e prezzi",
    "totale": "Totale del contratto, IVA esclusa",
    "data_oggi": "Data di generazione del documento",
}

DEFAULT_TEMPLATE_NAME = "Contratto di locazione temporanea"
# The starting template text lives in a separate file: it is text, not code, so
# it is easier to read and fix. It is a draft that a lawyer should review
# before real use.
DEFAULT_TEMPLATE = (Path(__file__).parent / "default_template.txt").read_text(encoding="utf-8")


def euro(value: Decimal) -> str:
    # 1234.5 -> "1.234,50 EUR". We write "EUR" and not the symbol: the standard
    # PDF fonts do not always have the euro sign.
    text = f"{value:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"{text} EUR"


def italian_date(value: date) -> str:
    return value.strftime("%d/%m/%Y")


def placeholder_values(contract: Contract, today: date) -> dict[str, str]:
    lines = []
    for period in contract.periods:
        _, sale = period_amounts(period)
        if period.pricing == Pricing.SETTIMANALE:
            lines.append(
                f"- {period.label}: {period.weeks:g} settimane a {euro(period.sale_price)} "
                f"a settimana = {euro(sale)}"
            )
        else:
            lines.append(f"- {period.label}: {period.weeks:g} settimane, a corpo {euro(sale)}")
    center = contract.shopping_center
    return {
        "operatore": contract.operator_name,
        "centro_commerciale": center.name,
        "citta": center.city or "",
        "postazione": contract.location or "",
        "data_inizio": italian_date(contract.start_date),
        "data_fine": italian_date(contract.end_date),
        "periodi": "\n".join(lines),
        "totale": euro(contract_totals(contract).sale),
        "data_oggi": italian_date(today),
    }


# A word in square brackets, on a single line, at most 40 characters.
_PLACEHOLDER = re.compile(r"\[([^\[\]\n]{1,40})\]")
_BY_LABEL = {label.lower(): key for key, label in LABELS.items()}


def render_text(template: str, values: dict[str, str]) -> str:
    """Replace [Operatore] and the other placeholders with the values. An
    unknown placeholder, or one without a value, stays as it is so it gets
    noticed.
    """

    def replace(match: re.Match[str]) -> str:
        key = _BY_LABEL.get(match.group(1).strip().lower())
        return values[key] if key in values else match.group(0)

    return _PLACEHOLDER.sub(replace, template)


def contract_pdf(contract: Contract, template: str, today: date) -> bytes:
    text = render_text(template, placeholder_values(contract, today))
    pdf = FPDF(format="A4")
    pdf.set_title(f"Contratto {contract.operator_name}")
    pdf.set_creator("EyesOn")
    pdf.set_margins(20, 20, 20)
    pdf.add_page()
    pdf.set_font("Helvetica", size=11)
    # The standard PDF fonts cover latin-1 (accented letters included): a
    # character outside that set becomes "?" instead of breaking the PDF.
    safe = text.encode("latin-1", "replace").decode("latin-1")
    pdf.multi_cell(0, 6, safe)
    return bytes(pdf.output())
