# 0022. Fixed costs, payslips and F24 forms

Status: accepted

## Decision

Company costs that are not on center invoices (salaries, office,
accountant, software) are entered as recurring (monthly, quarterly, yearly,
with start and end) or one-off, each with a category. They reduce profit in
the month they fall in. Payslips and F24 tax forms can be imported from PDF:
the file is read on the server, never stored, shown for review and then
turned into costs; the same document cannot be imported twice. Outgoing
bank movements can pay an installment or create a one-off cost.

## Consequences

Profit includes the real cost of running the company, not just the margin
on spots.
