# 0007. Attributing invoice lines to shopping centers

Status: accepted

## Context

Invoices do not have a "center" field. A line says something like "rent of
spot at Lucerna, period 01/03-31/03" or "service fee, Ametista and Orione".
One invoice can concern several centers, and some costs belong to none.

## Decision

Attribution works per line, not per document. The engine applies these
rules in order of reliability:

1. A manual choice for the document wins over everything.
2. Keywords of each center found in the line text. Short keywords must be
   whole words, long ones can be part of a word; between nested keywords the
   longest wins ("gran valmora" does not also count as "valmora"). A line
   naming several centers is split evenly.
3. Lines without a center in a document that has recognised ones follow the
   proportion of those lines; if only the heading names a center, the
   heading wins.
4. A reversal or refund that references an invoice ("rif. fattura 210 del
   03/09/2025") goes where that invoice went.
5. The FIC expense category, unless the supplier is marked "always
   overheads".
6. A saved rule for the client or supplier (optionally limited to one year),
   or the supplier linked to a center. It is skipped for counterparties that
   have lines in several centers in the same year: "always this center"
   would be wrong for them.
7. Otherwise the document stays in a queue to be assigned by hand, where the
   choice can become a rule. Overheads ("spese generali") are a valid answer.

For expenses with no center, the e-invoice XML is read as well, since the
property code often identifies the center. Recharges and fees are kept
apart from margins.

The result is stored in `line_allocations` but is always recomputable from
documents plus rules. A fingerprint per year (a digest of every allocation)
makes it possible to check that two environments give exactly the same
answer.

## Consequences

The rules are explainable to a non-technical user ("it says Lucerna, so it
goes to Lucerna"). The queue never silently disappears: a document is
either attributed by a rule someone can read, or waiting for a decision.
