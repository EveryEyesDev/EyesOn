"""Reading invoice lines: item type, period, Christmas (ADR-0007).

The examples come from real invoice descriptions, with the names removed.
"""

from datetime import date

from app.attribution.lines import (
    LineKind,
    is_christmas_period,
    line_kind,
    mentions_christmas,
    merge,
    parse_period,
)

JAN_2026 = date(2026, 1, 7)


def test_item_type_from_the_product_name():
    assert line_kind("LOCAZIONE EXPO TEMPORANEA Locazione stand espositivo") == LineKind.CANONE
    assert line_kind("ACCONTO PER BLOCCO POSTAZIONE presso Tarvo") == LineKind.CANONE
    assert line_kind("RESTITUZIONE ACCONTO rif fattura 189") == LineKind.CANONE
    assert line_kind("SPESE DA NOI SOSTENUTE registrazione contratto di locazione") == (
        LineKind.RIADDEBITO
    )
    assert line_kind("BOLLO") == LineKind.RIADDEBITO
    assert line_kind("PRESIDIO montaggio stand") == LineKind.SERVIZIO
    assert line_kind("Ricerca location e fee di commercializzazione") == LineKind.FEE
    assert line_kind("Proforma n. 4 del 25/07/2025") == LineKind.ALTRO


def test_item_type_of_center_invoices():
    assert line_kind("Centro commerciale LUCERNA Nostro corrispettivo") == LineKind.CANONE
    assert line_kind("CONCESS. PRECARIA COVER DAL 01/01/2025") == LineKind.CANONE
    assert line_kind("Noleggio casette di Natale") == LineKind.SERVIZIO
    assert line_kind("Elaborazione dati contabilità") == LineKind.ALTRO


def test_period_with_dates():
    text = "periodo dal 05/01/2026 AL 01/02/2026"
    assert parse_period(text, JAN_2026) == (date(2026, 1, 5), date(2026, 2, 1))
    assert parse_period("periodo 30.12.2024 al 02.02.2025", JAN_2026) == (
        date(2024, 12, 30),
        date(2025, 2, 2),
    )
    assert parse_period("conc. spazio 01-01-2025 - 31-01-2025", JAN_2026) == (
        date(2025, 1, 1),
        date(2025, 1, 31),
    )
    assert parse_period("LOCAZ. 01-07-25/30-09-25", JAN_2026) == (
        date(2025, 7, 1),
        date(2025, 9, 30),
    )


def test_period_without_year_takes_the_document_year():
    assert parse_period("presso Lucerna dal 27.04 al 17.05", date(2026, 4, 22)) == (
        date(2026, 4, 27),
        date(2026, 5, 17),
    )
    # Across the new year the start belongs to the year before.
    assert parse_period("dal 15.12 al 10.01", date(2026, 1, 3)) == (
        date(2025, 12, 15),
        date(2026, 1, 10),
    )


def test_period_with_months_in_words():
    assert parse_period("periodo GENNAIO 2026", JAN_2026) == (date(2026, 1, 1), date(2026, 1, 31))
    assert parse_period("periodo gennaio-febbraio-marzo-aprile 2026", JAN_2026) == (
        date(2026, 1, 1),
        date(2026, 4, 30),
    )


def test_period_of_scattered_days():
    # "periodo 9-10-11" on a January invoice: three days of January.
    assert parse_period("Nimbo Valmora periodo 9-10-11", JAN_2026) == (
        date(2026, 1, 9),
        date(2026, 1, 11),
    )
    # The written month wins: it is not the whole of November.
    assert parse_period("periodo 28-29-30 novembre", date(2025, 12, 2)) == (
        date(2025, 11, 28),
        date(2025, 11, 30),
    )


def test_wrong_year_in_a_short_period():
    # "11.04.2025 al 03.05.2026" on an April 2026 invoice: three weeks.
    assert parse_period("periodo 11.04.2025 al 03.05.2026", date(2026, 4, 8)) == (
        date(2026, 4, 11),
        date(2026, 5, 3),
    )


def test_a_yearly_contract_stays_yearly():
    assert parse_period("dal 08.06.2026 al 07.06.2027", date(2026, 4, 22)) == (
        date(2026, 6, 8),
        date(2027, 6, 7),
    )


def test_line_without_period():
    assert parse_period("ACCONTO PER BLOCCO POSTAZIONE presso Alle Querce", JAN_2026) is None
    # A single date (the invoice being referenced) is not a period.
    assert parse_period("RESTITUZIONE ACCONTO rif fattura 189 del 25/08/2025", JAN_2026) is None


def test_christmas():
    assert mentions_christmas("Lucerna per Villaggio di Natale")
    assert mentions_christmas("presso Tarvo periodo Natalizio")
    assert mentions_christmas("per casette di natale")
    assert not mentions_christmas("presso Lucerna periodo dal 01/06 al 28/06")
    assert is_christmas_period(date(2025, 11, 14), date(2026, 1, 11))
    assert is_christmas_period(date(2025, 12, 22), date(2025, 12, 28))
    assert not is_christmas_period(date(2025, 6, 1), date(2025, 12, 31))
    assert not is_christmas_period(date(2025, 11, 1), date(2025, 11, 30))


def test_periods_merged_when_they_touch():
    periods = [
        (date(2025, 1, 5), date(2025, 2, 1)),
        (date(2025, 2, 2), date(2025, 3, 1)),
        # A five-day gap between two invoices: the presence is continuous.
        (date(2025, 3, 6), date(2025, 4, 1)),
        (date(2025, 6, 1), date(2025, 6, 30)),
    ]
    assert merge(periods) == [
        (date(2025, 1, 5), date(2025, 4, 1)),
        (date(2025, 6, 1), date(2025, 6, 30)),
    ]
