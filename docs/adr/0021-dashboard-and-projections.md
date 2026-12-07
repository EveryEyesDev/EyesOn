# 0021. Dashboard periods, comparisons and year-end projections

Status: accepted

## Decision

- Any period can be chosen (presets or two dates, across years) and compared
  with another: the same period last year by default. The period lives in
  the URL, so a view can be bookmarked or shared.
- Margin is sales minus purchases attributed to centers; profit subtracts
  the company's fixed costs. Partial months are marked as such.
- Years that were never imported are flagged instead of producing a
  meaningless +300%.
- Projections extend the year: what is already invoiced, plus contracts for
  the rest of the year split by days, plus an estimate for positions without
  a contract. Christmas markets get their own forecast from contracts or,
  without them, the season's invoices.

## Consequences

Every number on the page has an explanation one tap away, because a figure
nobody can trace is a figure nobody trusts.
