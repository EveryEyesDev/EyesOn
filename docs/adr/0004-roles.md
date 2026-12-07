# 0004. Three roles, checked on the backend

Status: accepted

## Context

Office staff see everything; operators in the field should only see the
short-term spots they work on.

## Decision

| Role | Sees | Can do |
|---|---|---|
| `admin` | everything | everything, including users, integrations and the audit log |
| `amministrazione` | everything | works on the data, no user or integration management |
| `operatore` | spots and markets, reminders | works on spots |

Each router declares `require_role(...)`. The frontend menu hides what a role
cannot use, but that is convenience; the backend check is the protection and
every module has tests for it. There is no sign-up: the admin creates users,
and the first admin is created from the command line.

## Consequences

Adding a role means touching routers explicitly, which is the point.
