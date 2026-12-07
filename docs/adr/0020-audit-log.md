# 0020. An audit log of sensitive actions

Status: accepted

## Decision

An `audit_log` table records who did what and when: logins, failures,
lockouts, user and role changes, FIC connections and syncs, proformas,
signatures, bank matches, dunning emails. Entries never contain passwords,
codes or tokens. The app only appends; clearing the log requires the
admin's password and leaves a row naming who cleared it. The admin reads
it from a page with filters.

## Consequences

Disputes ("who matched this payment?") have an answer. Alerting on top of
the log is not implemented yet.
