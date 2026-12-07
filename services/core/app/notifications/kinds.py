"""The notification types every user can turn on or off (ADR-0012).

Two families:
- "every morning": computed by the send-notifications command at 8;
- "immediately": sent when the thing happens (signature, payment...).

Roles say who can receive them: an operator does not see invoices and
proformas, so they cannot even pick those. All on by default.
"""

from dataclasses import dataclass
from typing import Literal

from app.auth.models import Role

STAFF = (Role.ADMIN, Role.AMMINISTRAZIONE)
EVERYONE = (Role.ADMIN, Role.AMMINISTRAZIONE, Role.OPERATORE)


@dataclass(frozen=True)
class Kind:
    key: str
    title: str
    description: str
    when: Literal["mattina", "subito"]
    roles: tuple[Role, ...]


KINDS = [
    Kind(
        "promemoria",
        "Promemoria di oggi",
        "Le cose da fare per oggi o rimaste indietro, tue o di tutti.",
        "mattina",
        EVERYONE,
    ),
    Kind(
        "spot_scadenza",
        "Spot e mercatini in scadenza",
        "Gli spazi temporanei che finiscono nei prossimi giorni.",
        "mattina",
        EVERYONE,
    ),
    Kind(
        "proforma_scaduti",
        "Proforma scaduti",
        "I proforma emessi e non ancora pagati dopo la scadenza.",
        "mattina",
        STAFF,
    ),
    Kind(
        "documenti_da_associare",
        "Fatture da associare",
        "Le fatture dell'anno che non sono ancora attribuite a un centro.",
        "mattina",
        STAFF,
    ),
    Kind(
        "contratto_firmato",
        "Contratto firmato",
        "Quando un operatore firma un contratto con YouSign, o lo rifiuta.",
        "subito",
        STAFF,
    ),
    Kind(
        "proforma_pagato",
        "Proforma pagato",
        "Quando l'estratto conto chiude il pagamento di un proforma.",
        "subito",
        STAFF,
    ),
    Kind(
        "importazione_fic",
        "Importazione da Fatture in Cloud",
        "Quando finisce (o non riesce) un'importazione che hai avviato tu.",
        "subito",
        STAFF,
    ),
    Kind(
        "nuovo_accesso",
        "Nuovo accesso",
        "Quando qualcuno entra con il tuo utente: se non sei tu, te ne accorgi subito.",
        "subito",
        EVERYONE,
    ),
]
BY_KEY = {kind.key: kind for kind in KINDS}


def available(role: Role) -> list[Kind]:
    return [kind for kind in KINDS if role in kind.roles]
