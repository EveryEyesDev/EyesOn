# 0003. Server-side sessions, Argon2id, TOTP and QR device login

Status: accepted

## Context

Few internal users, sensitive financial data, and no wish to depend on an
external identity provider for a handful of accounts.

## Decision

- Passwords hashed with Argon2id, minimum 12 characters, no composition
  rules. Same error and same timing for unknown email and wrong password.
- Lockout after 5 failures for 15 minutes, per account.
- Sessions stored in PostgreSQL. The cookie (`__Host-sessione`, `HttpOnly`,
  `Secure`, `SameSite=Strict`) carries a random token; the database stores
  its SHA-256. The token rotates after the second factor. Lifetimes: 5
  minutes between the two steps, 2 hours idle, 12 hours absolute, or 30 days
  (7 idle) on a remembered device.
- TOTP as second factor, codes valid once, one step of clock drift accepted.
  `TWO_FACTOR_REQUIRED` and `PASSWORD_CHANGE_REQUIRED` turn the two checks on
  per environment.
- CSRF: `SameSite=Strict` plus an `Origin` check on every state-changing
  request.
- QR device login: a computer shows a two-minute, single-use QR; a phone that
  is already logged in scans it, sees who is asking and approves. The
  computer polls and receives its own session.
- No reset by email: the admin assigns a temporary password.

## Alternatives

- JWTs in the browser: cannot be revoked before they expire, so disabling a
  user would not log them out.
- Auth0, Clerk, Cognito: monthly cost and user data at a third party for a
  few accounts.
- SMS codes: cost, carrier dependency and SIM swapping.

## Consequences

Every request costs a session lookup, which is trivial at this scale. If
`ENCRYPTION_KEY` is lost, every user has to set up TOTP again.
