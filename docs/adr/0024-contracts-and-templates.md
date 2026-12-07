# 0024. Contracts, templates and placeholders

Status: accepted

## Decision

Contracts hold periods with weekly purchase and sale prices (and a
different Christmas price), or a lump sum for markets; the backend computes
totals with the same rules as the spreadsheet the company used before.
Contract and proforma texts come from editable templates with placeholders
such as `[Operatore]` or `[Centro commerciale]`. Placeholders are replaced
by plain string substitution, never by a template engine. A signed contract
is locked, except for the FIC client to invoice, which is not part of the
signed text.
