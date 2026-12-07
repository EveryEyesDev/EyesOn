# 0008. Money as Decimal, and where the leftover cents go

Status: accepted

## Context

Splitting 100.00 across three centers does not divide evenly, and totals
must match the invoices to the cent.

## Decision

- Amounts are `NUMERIC(14,2)` in PostgreSQL and `Decimal` in Python. Floats
  are never used for money. The API sends amounts as strings.
- When a line is split, every share but one is rounded to the cent and the
  last center in alphabetical order takes the remainder. Alphabetical, not by
  id, because ids differ between databases: the rule gives the same result on
  any machine.
- Credit notes are stored as negative amounts.

## Consequences

Totals per center add up to the invoice total exactly, and the fingerprint
of ADR-0007 stays stable.
