# Security

[Italiano](security.it.md)

EyesOn handles invoices, contracts, bank movements and payroll figures of a
small company. The users are a handful of employees, there is no public
sign-up, and the most valuable things an attacker could get are the
financial data and the ability to issue documents on the company's
invoicing account. The design follows the OWASP Top 10 (2025), the OWASP API
Security Top 10 and ASVS level 2 as a checklist, and every feature was
reviewed against them before being merged.

## Threat model in one page

| Asset | Main threats | Where it is handled |
|---|---|---|
| User accounts | credential stuffing, brute force, session theft | Argon2id, per-account lockout, server-side sessions, optional TOTP |
| Financial data | broken access control, IDOR, injection | role check on every endpoint, ORM only, typed ids |
| Fatture in Cloud account | issuing a real invoice by mistake or on purpose | proforma-only client, minimal OAuth scopes (ADR-0006) |
| Integration secrets | leak from the repo, the DB or logs | `.env` only, Fernet at rest, gitleaks, redacted validation errors |
| The server | supply chain, container escape, open ports | pinned dependencies, 7-day quarantine, non-root read-only containers, pull-based deploy |

## Authentication and sessions (ADR-0003)

- **Passwords** are hashed with Argon2id. Minimum 12 characters, no
  composition rules, as NIST and ASVS suggest. A wrong email and a wrong
  password give the same message and take the same time: a dummy hash is
  verified when the user does not exist.
- **Lockout** after 5 failures for 15 minutes, per account, so spreading the
  attempts over many IPs does not help.
- **Two-factor authentication** with TOTP (any authenticator app). Codes are
  accepted one step before and after, and each code works only once.
  `TWO_FACTOR_REQUIRED` and `PASSWORD_CHANGE_REQUIRED` switch the two
  checks on; the production template turns both on.
- **Sessions live in PostgreSQL**, not in a JWT. The browser gets a random
  token in a `__Host-` cookie that is `HttpOnly`, `Secure` and
  `SameSite=Strict`; the database stores only its SHA-256. Logging out,
  deactivating a user or changing a password deletes rows, so access ends
  immediately. The token is rotated after the second factor (session
  fixation). Lifetimes: 5 minutes between password and code, 2 hours idle,
  12 hours absolute; 30 days (7 idle) on a device the user chose to remember.
- **QR device login**: a computer shows a QR that is valid for 2 minutes and
  once; a phone that is already logged in scans it, sees which browser, OS
  and IP is asking, and approves. The QR carries an opaque code, never a
  token.
- **No password reset by email.** It would add a mail dependency and a link
  that works as a key. The admin assigns a temporary password instead, and
  the reset is recorded in the audit log.

## Access control

Three roles (ADR-0004): `admin`, `amministrazione` (accounting) and
`operatore`. Every router depends on `require_role(...)`; hiding a button in
the UI is never the protection. Only four endpoints are public on purpose:
login, health, the Fatture in Cloud OAuth callback (protected by a one-time
`state`) and the YouSign webhook (protected by an HMAC signature). Ids coming
from page URLs are validated as numbers before they reach the backend, and
each module has tests that call its endpoints with the wrong role.

## CSRF, CORS and the browser

- `SameSite=Strict` cookies, plus an **Origin check**: the backend rejects
  any `POST`, `PUT`, `PATCH` or `DELETE` whose `Origin` header is not in
  `ALLOWED_ORIGINS`. Browsers set `Origin` themselves and other sites cannot
  forge it. Only `/api/webhooks/` is exempt, because a server calls it.
- No CORS: the frontend proxies `/api/*`, so everything is same-origin.
- **Content-Security-Policy with a per-request nonce** (ADR-0005), built in
  `apps/web/src/proxy.ts`: `script-src 'self' 'nonce-…' 'strict-dynamic'`,
  no `unsafe-inline` for scripts or styles in production,
  `frame-ancestors 'none'`, `object-src 'none'`, `form-action 'self'`.
  Every page is rendered per request so that it can carry the nonce.
- HSTS for two years with subdomains, `nosniff`, a strict
  `Referrer-Policy` and a `Permissions-Policy` that disables everything
  except the camera for the app itself (QR scanning).
- Password forms use `method="post"` and keep the submit button disabled
  until hydration, so a fast submit can never put a password in a URL.

## Input, output and injection

- All queries go through SQLAlchemy; no SQL is built from strings.
- Pydantic validates every request body. Validation errors say which field
  is wrong and why, but **never echo the submitted value**: FastAPI's default
  would print a rejected password back.
- Contract, proforma and email templates replace `[Placeholder]` tokens with
  plain string replacement. No `str.format`, no template engine that can
  evaluate expressions.
- The rich field editor builds its DOM with `createElement` and
  `textContent`, never `innerHTML`. React escapes everything else and there
  is no `dangerouslySetInnerHTML`.
- E-invoice XML from Fatture in Cloud is parsed without entity expansion,
  and attachment URLs are checked against an allowlist before download.
- Every request body is capped at 8 MB while it streams, including chunked
  requests without `Content-Length` (`app/limits.py`).

## SSRF

Push subscription endpoints are URLs supplied by the browser. The backend
accepts only `https` URLs on the known push services (Google, Mozilla, Apple,
Microsoft), with no custom port, no credentials and no redirects, and checks
again at send time. Otherwise a user could make the server call internal
addresses such as cloud metadata endpoints.

## Secrets and data at rest (ADR-0019)

- Secrets live in the `.env` of each environment, never in the repository.
  gitleaks runs as a pre-commit hook and over the full Git history in CI.
- TOTP secrets and the Fatture in Cloud OAuth tokens are encrypted with
  Fernet using `ENCRYPTION_KEY`, which is not stored in the database.
- The OAuth `state` is stored as a hash, lasts 10 minutes and works once.
- Tax codes read from payslips are not stored in clear text.
- Logs never contain passwords, codes, tokens or cookies; Caddy's access log
  drops the `Cookie` and `Set-Cookie` headers.

## Business logic safeguards

Some of the most important controls are not about the web stack at all:

- **EyesOn can never create an invoice on Fatture in Cloud.** The client
  refuses any document type other than a proforma before touching the
  network, and the OAuth scopes only allow writing proformas. A real invoice
  would go to the national e-invoicing system and could not be deleted.
- Automatic bank matching only happens when there is no ambiguity: same
  amount on two proformas without a name in the reference means no match,
  never a guess (ADR-0009).
- A contract out for signature is locked; only the signed webhook or a
  cancellation unlocks it.
- Automatic dunning stops if the bank statement is older than a few days, so
  it never chases someone who has already paid (ADR-0011).

## Audit log (ADR-0020)

Logins and failures, lockouts, role changes, user creation and deletion,
FIC syncs, proformas, signatures, bank matches and dunning emails are
written to `audit_log` with who, when and what, never secrets. Clearing the
log requires the admin's password and leaves a row saying who did it.

## Supply chain and CI (ADR-0017)

- Locked dependencies (`uv.lock`, `package-lock.json`); `uv sync --locked`
  and `npm ci` in CI and in the Docker builds.
- uv ignores versions younger than 7 days and Dependabot has the same
  cooldown: most compromised packages are pulled before then.
- GitHub Actions pinned to commit SHAs; the workflow token is read-only and
  only the image jobs get `packages: write`.
- `pip-audit`, `npm audit --omit=dev`, Semgrep (`p/owasp-top-ten`, Python,
  TypeScript, Next.js) and ruff's bandit rules block the merge.
- Containers run as a non-root user, with a read-only filesystem, all
  capabilities dropped and `no-new-privileges`.
- Deployment is pulled by the server; GitHub has no key to it and the
  server has no SSH port open to the internet (ADR-0015).

## OWASP Top 10 (2025) mapping

| Risk | How EyesOn addresses it |
|---|---|
| A01 Broken Access Control | Role dependency on every router, four deliberate public endpoints, permission tests per module, numeric ids |
| A02 Security Misconfiguration | API docs off in production, strict security headers, `TrustedHostMiddleware`, validation errors without input echo |
| A03 Software Supply Chain Failures | Lock files, 7-day quarantine, SHA-pinned actions, audits and gitleaks in CI |
| A04 Cryptographic Failures | Argon2id, hashed session tokens, Fernet for secrets, HTTPS only with HSTS |
| A05 Injection | ORM only, safe placeholder replacement, no `innerHTML`, XML without entity expansion |
| A06 Insecure Design | Proforma-only FIC client, no guessing in reconciliation, locked contracts during signature |
| A07 Authentication Failures | Lockout, optional TOTP with single-use codes, session rotation and expiry, uniform errors |
| A08 Software or Data Integrity Failures | HMAC-verified webhooks, idempotent event handling, Origin check on writes |
| A09 Logging and Alerting Failures | Audit log of sensitive actions; push alert to the user's devices on every new login |
| A10 Mishandling of Exceptional Conditions | All-or-nothing FIC import, external errors mapped to 502 without internals, body size limit |

## Known gaps

Written down on purpose, because a security document that claims nothing is
missing is not believable:

- **No per-IP rate limiting.** The account lockout stops password guessing on
  one account, but a slow spray across many accounts is not throttled at the
  edge. Caddy's rate-limit module or a CDN rule would be the next step.
- **No external alerting.** Lockouts and failed logins are in the audit log
  and the user gets a push on new logins, but nothing pages an operator.
- **2FA is optional** in the code to keep the demo easy to try; production
  should set `TWO_FACTOR_REQUIRED=true`, as the template does.
- **Backups** rely on the managed PostgreSQL provider's point-in-time
  restore; there is no independent off-site copy.

## Reporting a vulnerability

Please open a private security advisory on GitHub instead of a public issue.
