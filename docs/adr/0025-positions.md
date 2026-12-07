# 0025. Positions: fixed, temporary and Christmas markets

Status: accepted

## Decision

Positions (who, where, which brand, how long) are derived from rent lines
on invoices. A contract of a year or more is fixed, shorter is temporary,
one over the Christmas season is a market. Brands written on the line decide
the sector line by line; otherwise the sector chosen for the operator
applies. When the invoices mislead (four-week invoices on a yearly
contract), the type can be set by hand with a confirmation, and filtered
later.
