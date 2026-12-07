# 0006. Fatture in Cloud: OAuth, local copy, yearly import, proforma only

Status: accepted

## Context

All the company's invoices live in Fatture in Cloud. The app needs them to
compute margins, and needs to issue proformas from contracts. Issuing a real
invoice by mistake would be serious: it goes to the national e-invoicing
system and cannot be deleted.

## Decision

- OAuth2 authorization code flow, tokens encrypted at rest, refreshed
  automatically. The `state` is hashed, short-lived and single-use.
- Minimal scopes: read clients, suppliers, issued invoices and credit notes,
  received documents; write proformas only.
- The client refuses any document type other than a proforma before calling
  the network. The rule is enforced twice: by scope and by code.
- Documents are copied locally and the sync re-reads a whole year, updating
  what changed by FIC id. It runs in the background, in pages of 100 with
  batched queries, all or nothing, one at a time.
- A restart closes interrupted imports, and deployments wait for running
  ones.

## Alternatives

- A manual API token: simpler, but it never expires and cannot be revoked
  from the app.
- Incremental sync ("only changes"): fewer calls, but it can miss edited
  documents. A year is a few dozen pages.

## Consequences

The local copy makes every report fast and testable offline. It can be a few
minutes behind FIC until the next sync.
