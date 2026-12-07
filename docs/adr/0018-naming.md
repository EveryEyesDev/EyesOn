# 0018. English code, Italian domain language and UI

Status: accepted

## Context

The users are Italian, the invoices are Italian, and the domain has terms
with no clean English equivalent (proforma, merceologia, spese generali).

## Decision

- Code structure, comments, docstrings, tests, CLI and documentation are in
  English.
- Domain identifiers and enum values stay Italian where they are the
  business vocabulary (`Role.AMMINISTRAZIONE`, `ProformaStatus.EMESSO`), in
  the spirit of a ubiquitous language: the words in the code are the words
  the users say.
- Everything the user sees, including API error messages, is Italian. Route
  folders follow the Italian URLs.

## Consequences

A reader needs a small glossary, which is in the architecture document.
