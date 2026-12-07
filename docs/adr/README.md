# Architecture decision records

Each record explains one decision: the context, what was chosen, what was
considered and rejected, and what it costs. They are short on purpose.
Records are not rewritten when things change; a newer record supersedes the
older one and says so.

| # | Decision |
|---|---|
| [0001](0001-single-python-backend.md) | A single Python backend; Next.js is only the UI |
| [0002](0002-pwa-instead-of-native-app.md) | An installable PWA instead of a native app |
| [0003](0003-authentication.md) | Server-side sessions, Argon2id, TOTP and QR device login |
| [0004](0004-roles.md) | Three roles, checked on the backend |
| [0005](0005-csp-with-nonce.md) | Content-Security-Policy with a per-request nonce |
| [0006](0006-fatture-in-cloud.md) | Fatture in Cloud: OAuth, local copy, yearly import, proforma only |
| [0007](0007-attribution-to-centers.md) | Attributing invoice lines to shopping centers |
| [0008](0008-money-and-rounding.md) | Money as Decimal, and where the leftover cents go |
| [0009](0009-bank-reconciliation.md) | Bank reconciliation that never guesses |
| [0010](0010-yousign-e-signature.md) | E-signature with YouSign and signed webhooks |
| [0011](0011-dunning-with-resend.md) | Payment reminders with Resend, manual and automatic |
| [0012](0012-web-push.md) | Standard Web Push without a third-party service |
| [0013](0013-removable-demo-data.md) | Demo data that can be removed with one command |
| [0014](0014-hosting.md) | Hosting: a small VPS and managed PostgreSQL |
| [0015](0015-pull-based-deploy.md) | Pull-based deployment with automatic rollback |
| [0016](0016-self-hosted-frontend.md) | Frontend on the same VPS, behind Caddy |
| [0017](0017-quality-gates-and-supply-chain.md) | Quality gates and supply chain defences |
| [0018](0018-naming.md) | English code, Italian domain language and UI |
| [0019](0019-secrets-and-encryption.md) | Secrets in the environment, encryption at rest |
| [0020](0020-audit-log.md) | An audit log of sensitive actions |
| [0021](0021-dashboard-and-projections.md) | Dashboard periods, comparisons and year-end projections |
| [0022](0022-fixed-costs.md) | Fixed costs, payslips and F24 forms |
| [0023](0023-mobile-first-ui.md) | UI rules: no horizontal scroll, lists become cards |
| [0024](0024-contracts-and-templates.md) | Contracts, templates and placeholders |
| [0025](0025-positions.md) | Positions: fixed, temporary and Christmas markets |
| [0026](0026-reminders-and-calendar.md) | Staff reminders and the deadline calendar |
