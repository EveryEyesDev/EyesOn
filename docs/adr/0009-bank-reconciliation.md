# 0009. Bank reconciliation that never guesses

Status: accepted

## Context

Operators pay by bank transfer, often with vague references, sometimes in
installments, sometimes one transfer for two documents. The worst possible
mistake is putting a payment meant for center A on an invoice of center B.

## Decision

Bank statements are uploaded as CSV and matched to open proformas and
invoices:

- Only incoming movements, and only documents dated on or before the
  payment.
- Amount equal to what is left on exactly one document: matched. If there
  are several, the one whose operator or number is named in the reference
  wins; if none is named, no match.
- A smaller amount (deposit) only when the reference names the operator and
  there is a single open document that can contain it.
- A larger amount (one transfer for several documents) is never matched
  automatically.
- A document becomes paid when its payments reach the total, on the date of
  the last one.

Outgoing movements can be matched by hand to received invoices, to an
installment of a fixed cost, or turned into a one-off cost (bank fees).
Manual matching shows the most likely candidates first but never decides.

## Consequences

Some payments wait for a human. That is the intended trade: a wrong
automatic match costs much more than a manual click.
