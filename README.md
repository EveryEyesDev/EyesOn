# EyesOn

[Italiano](README.it.md)

Back-office web app for a company that rents spots inside shopping centers
and sublets them to retail operators. It imports the company's invoices from
Fatture in Cloud, works out the margin of every shopping center, and keeps
contracts, proformas, e-signatures, bank payments, reminders and fixed costs
in one place.

This is the public version of a system I designed and built for a real
client, where it is in production. Names, figures and branding are made up;
the code, the architecture and the decisions are the real ones.

## What it does

- **Margins per shopping center.** Every invoice line is attributed to a
  center from its text, with rules a non-technical user can read and
  correct. Any period can be compared with any other.
- **Year-end projections** from what is already invoiced, the contracts in
  place and the Christmas season.
- **Contracts** with weekly prices, generated as PDF from editable templates
  and signed remotely through YouSign.
- **Proformas** generated from contracts and issued on Fatture in Cloud. The
  app can write proformas and nothing else there, by design.
- **Bank reconciliation** from the bank's CSV export, with matching rules that
  never guess when two documents could fit.
- **Payment reminders** by email, written from templates and sent through
  Resend, by hand or automatically.
- **Fixed costs**, including salaries and taxes read from payslip and F24
  PDFs, so profit is margin minus the real cost of running the company.
- **Installable on phones** (PWA) with push notifications, a QR login from
  the phone to a desktop browser, and lists that turn into cards on small
  screens.

## Stack

| Layer | Technology |
|---|---|
| Frontend | Next.js 16 (App Router), React 19, TypeScript, Tailwind CSS 4 |
| Backend | Python 3.13, FastAPI, SQLAlchemy 2, Alembic, Pydantic 2 |
| Database | PostgreSQL 17 |
| Auth | Server-side sessions, Argon2id, TOTP, QR device login |
| Integrations | Fatture in Cloud (OAuth2), YouSign, Resend, Web Push (VAPID) |
| Tooling | uv, ruff, pytest, ESLint, pre-commit, gitleaks, Semgrep, Dependabot |
| Runtime | Docker, Caddy, systemd timers, GitHub Actions, ghcr.io |

## Architecture

```
Browser / PWA ──► Next.js (UI, CSP nonce, /api rewrite) ──► FastAPI ──► PostgreSQL
                                                              │
                         Fatture in Cloud, YouSign, Resend, Web Push
```

The Python backend is the only owner of the data; Next.js renders pages and
forwards `/api/*`, so the browser sees a single origin and never holds a
token. More in [docs/architecture.md](docs/architecture.md).

## Running it locally

Requirements: Python 3.13 with [uv](https://docs.astral.sh/uv/), Node.js 24,
and PostgreSQL 17 (the included `compose.yaml` starts one with Docker).

```sh
docker compose up -d
```

Backend, from `services/core`:

```sh
cp .env.example .env
# put a key in ENCRYPTION_KEY, the command to generate one is in the file
uv sync
uv run alembic upgrade head
uv run python -m app.cli create-admin --email you@example.com --name "Your Name"
uv run python -m app.cli demo-load
uv run uvicorn app.main:create_app --factory --reload
```

Frontend, from `apps/web`:

```sh
cp .env.example .env.local
npm ci
npm run dev
```

Open http://localhost:3000 and log in with the admin you created.
`demo-load` fills an empty database with a fictional business: six shopping
centers, a dozen operators, almost two years of invoices, contracts,
proformas and fixed costs. `demo-statement statement.csv` writes a bank statement to
upload on the Bank page, built to exercise every reconciliation case.
`demo-remove` takes all of it away again.

Fatture in Cloud, YouSign, Resend and push notifications stay off until
their keys are in `.env`; see [docs/integrations.md](docs/integrations.md).

## Tests and checks

The backend tests run against a real PostgreSQL database whose name must end
in `_test` (the suite refuses anything else):

```sh
docker compose exec db createdb -U eyeson eyeson_test
cd services/core
TEST_DATABASE_URL=postgresql+psycopg://eyeson:eyeson_local@localhost:5432/eyeson_test uv run pytest
uv run ruff check . && uv run ruff format --check .
```

```sh
cd apps/web
npm run lint && npm run typecheck && npm run build
```

CI runs all of the above on every pull request, plus `alembic check`,
`pip-audit`, `npm audit`, gitleaks over the whole history and Semgrep with
the OWASP rules. Install the pre-commit hooks with `pre-commit install`.

## Repository layout

```
apps/web/          Next.js frontend
services/core/     FastAPI backend, migrations and tests
deploy/            production compose file, Caddyfile, update script, timers
docs/              architecture, security, integrations, deployment, ADRs
```

## Security

Server-side sessions in `__Host-` cookies, Argon2id, optional TOTP with
single-use codes, per-account lockout, an Origin check on every write, a
Content-Security-Policy with a per-request nonce, encrypted secrets at rest,
an audit log, SSRF-safe push subscriptions, and a Fatture in Cloud client
that refuses to create anything but a proforma. The full picture, mapped to
the OWASP Top 10 and with the known gaps written down, is in
[docs/security.md](docs/security.md).

## How it runs in production

One small VPS in Frankfurt runs Caddy, the Next.js frontend and the FastAPI
backend in hardened containers; the database is managed PostgreSQL in the
same region, so the server holds no data. CI publishes images to ghcr.io,
and the server pulls them every five minutes, runs the migrations, and rolls
back on its own if the new version does not come up healthy. It started on
Vercel plus a VPS; [docs/deployment.md](docs/deployment.md) tells why it
moved, what it costs and how to set up a new server.

## Documentation

- [Architecture](docs/architecture.md)
- [Security](docs/security.md)
- [Integrations](docs/integrations.md)
- [Deployment](docs/deployment.md)
- [Architecture decision records](docs/adr/README.md)

The user interface is in Italian, as is the domain vocabulary in the code
(proforma, centro, operatore): the app was built for Italian users and the
words in the code are the ones they use. Everything else is in English.
