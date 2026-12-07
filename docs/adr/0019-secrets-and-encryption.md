# 0019. Secrets in the environment, encryption at rest

Status: accepted

## Decision

- Configuration comes from environment variables through
  `pydantic-settings`; secrets are `SecretStr` so they do not end up in
  logs or reprs. `.env` files are never committed; templates list the names.
- Secrets that must live in the database (TOTP seeds, FIC OAuth tokens) are
  encrypted with Fernet. The key is in the environment, not in the database,
  so a database dump alone reveals nothing usable.
- Session tokens and OAuth states are stored only as hashes.

## Consequences

`ENCRYPTION_KEY` must be backed up outside the server. Rotating it means
reconnecting FIC and re-enrolling TOTP.
