# 0011. Payment reminders with Resend, manual and automatic

Status: accepted

## Context

Chasing overdue payments was done by hand, from memory.

## Decision

- Overdue items come from the same data as reconciliation, so a payment that
  arrived yesterday removes the item.
- Templates with placeholders, edited in the app. The user reviews the
  generated email and sends it through Resend's API.
- Headers cannot be injected (newlines refused, single recipient) and user
  text in HTML is escaped.
- Automatic mode: every morning, first reminder after N days late, second
  after M more days, then manual only. It writes only to known emails and
  pauses itself when the latest bank statement is too old.

## Alternatives

- SMTP from the server: deliverability, SPF/DKIM and bounces would be ours
  to manage.

## Consequences

Sending depends on a verified domain on Resend. Without keys, emails can be
prepared and read but not sent.
