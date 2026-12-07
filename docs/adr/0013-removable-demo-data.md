# 0013. Demo data that can be removed with one command

Status: accepted

## Context

The app needed to be shown with realistic data, sometimes on the same
database as real data, and the demo must never leak into real numbers or
reach Fatture in Cloud.

## Decision

`demo-load` creates contracts, proformas, a bank statement scenario that
exercises every reconciliation case, and, on an empty database, a whole
fictional business (centers, operators, sectors, two years of invoices).
Demo rows are marked (negative FIC ids, a `DEMO` note) and demo proformas are
never sent to FIC. `demo-remove` deletes exactly those rows and reverts
anything real that had been matched to them.

## Consequences

Anyone can clone the repository, run two commands and see a populated app.
