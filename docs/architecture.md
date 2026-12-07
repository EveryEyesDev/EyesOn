# Architecture

[Italiano](architecture.it.md)

EyesOn is a back-office web app for a company that rents spots inside
shopping centers and sublets them to retail operators: kiosks, temporary
spaces and Christmas markets. The company buys space from the centers'
landlords and sells it to operators by the week, so the question that
matters every day is "how much margin does each center make, and who still
has to pay?".

The app answers that by reading the company's invoices from Fatture in
Cloud (the Italian invoicing service it already uses), attributing every
invoice line to a shopping center, and putting contracts, proformas, bank
payments and fixed costs next to those numbers.

## The big picture

```mermaid
flowchart LR
    browser["Browser / installed PWA"]
    subgraph web["apps/web (Next.js 16)"]
        ui["Server components<br/>and client forms"]
        proxy["proxy.ts<br/>CSP nonce, login gate"]
        rewrite["/api/* rewrite"]
    end
    subgraph core["services/core (FastAPI)"]
        api["Routers per module"]
        domain["Domain services<br/>attribution, bank, proforma..."]
        orm["SQLAlchemy 2"]
    end
    db[("PostgreSQL 17")]
    fic["Fatture in Cloud"]
    ys["YouSign"]
    resend["Resend"]
    push["Browser push services"]

    browser -- "same origin, session cookie" --> proxy
    proxy --> ui
    ui -- "server-to-server" --> api
    browser -- "/api/*" --> rewrite --> api
    api --> domain --> orm --> db
    domain -- "OAuth2, read + proformas only" --> fic
    domain -- "signature requests" --> ys
    ys -- "signed webhooks" --> api
    domain -- "dunning emails" --> resend
    domain -- "Web Push (VAPID)" --> push
```

Two rules shape everything else (ADR-0001):

1. **The Python backend is the only owner of the data.** It holds the
   schema (SQLAlchemy models, Alembic migrations), the business rules and
   every integration. Next.js never opens a database connection.
2. **The browser only ever talks to one origin.** Next.js forwards `/api/*`
   to FastAPI, so the session cookie stays `HttpOnly` on a single domain and
   the backend needs no CORS at all.

## Repository layout

```
.
├── apps/web/                 Next.js frontend (App Router, React 19, Tailwind 4)
│   ├── src/app/              routes; (protetta)/ is the group behind login
│   ├── src/components/       shared UI: charts, dropdown, field template...
│   ├── src/lib/              API client, session, formatting, types
│   └── src/proxy.ts          CSP with a per-request nonce, login redirect
├── services/core/            FastAPI backend
│   ├── app/                  one package per business module
│   ├── migrations/           Alembic, one squashed initial migration
│   └── tests/                pytest against a real PostgreSQL
├── deploy/                   production: compose, Caddy, update script, timers
├── docs/                     this documentation and the ADRs
└── compose.yaml              local PostgreSQL for development
```

### Backend modules

Each package under `services/core/app/` follows the same shape:
`models.py` (SQLAlchemy), `schemas.py` when the API needs explicit input and
output models (Pydantic), `routes.py` (FastAPI router, thin) and a
`service.py` or a few focused modules with the actual rules.

| Package | What it does |
|---|---|
| `auth` | Users, roles, server-side sessions, TOTP, QR device login, admin |
| `fic` | Fatture in Cloud OAuth client and the yearly import |
| `attribution` | Invoice line reading, attribution to centers, dashboard, projections, sectors and positions |
| `contracts` | Shopping centers, contracts, templates, contract PDF |
| `proforma` | Proformas generated from contracts and issued on FIC |
| `signature` | YouSign requests and webhooks |
| `bank` | Bank statement parser, reconciliation, payments to collect and to make |
| `costs` | Company fixed costs, payslip and F24 PDF import |
| `dunning` | Payment reminders by email, manual and automatic |
| `notifications` | Web Push subscriptions and daily alerts |
| `reminders` | Staff to-do list and deadline calendar |
| `audit.py` | Append-only log of sensitive actions |
| `demo.py`, `demo_world.py` | Demo data that can be loaded and removed |

### Frontend

The frontend is mostly server components: a page calls the backend from the
Next.js server with the user's cookie (`src/lib/session.ts`), renders HTML
and ships very little JavaScript. Client components exist where there is
real interaction (forms, dropdowns, the QR scanner, charts' tooltips).

Charts are plain SVG rendered on the server, with no charting library: the
CSP forbids inline styles, and SVG attributes such as `width` are allowed,
so a bar is just a `<rect>`.

## Request lifecycle

A page load, for example the dashboard:

1. The browser asks `GET /` on the app domain.
2. `proxy.ts` checks that a session cookie exists (otherwise redirect to
   `/login`), generates a nonce and sets the Content-Security-Policy.
3. The page calls `requireUser()`, which asks the backend `GET /api/auth/me`
   server-to-server, forwarding the cookie. The result is cached for the
   rest of the request.
4. The page fetches its data (`/api/dashboard?...`) the same way and renders.

A mutation, for example matching a bank movement:

1. A client component calls `fetch("/api/bank/movements/42/link")`.
2. Next.js rewrites it to the backend. The browser has set `Origin` on its
   own; the backend rejects any state-changing request whose `Origin` is
   not in `ALLOWED_ORIGINS`.
3. The router resolves the session, checks the role, validates the body with
   Pydantic and calls the service, which writes inside one transaction and
   records an audit row.

## Domain in a nutshell

The vocabulary stays Italian in code and database (ADR-0018), because it is
the language of the invoices and of the people using the app:

| Term | Meaning |
|---|---|
| centro (commerciale) | A shopping center, recognised in invoices by keywords |
| operatore | A retail tenant that rents a spot from the company |
| postazione | A spot: who, where, which brand, for how long |
| fisso / temporaneo / mercatino | Contract of a year or more / under a year / Christmas market |
| merceologia | The operator's product sector |
| spese generali | Overheads: costs that belong to no center |
| proforma | A pro forma invoice; the only document EyesOn writes to FIC |
| estratto conto | Bank statement |
| sollecito | Payment reminder |

**Margin** is sales minus purchases attributed to a center over a period.
**Profit** is margin minus the company's fixed costs. Both can be compared
with any other period, and projections extend them to the end of the year
using contracts and the season's invoices (ADR-0021).

## Data model, briefly

- `documents` and `document_lines` mirror what was imported from FIC;
  amounts are `NUMERIC(14,2)` and `Decimal` in Python (ADR-0008).
- `line_allocations` stores how each line is split across centers. It is
  recomputed from the documents and the rules, so it can always be rebuilt
  and compared between environments with a fingerprint (ADR-0007).
- `contracts`, `contract_periods`, `proformas` and `bank_movements` carry
  the operational side; a proforma can be paid by several movements.
- `sessions` stores only a SHA-256 of the session token; TOTP secrets and
  OAuth tokens are encrypted with Fernet (ADR-0019).
- `audit_log` is append-only from the application's point of view
  (ADR-0020).

## Quality gates

Every pull request runs (ADR-0017): ruff and pytest (295 tests against a
real PostgreSQL), `alembic check` to catch missing migrations, ESLint,
`tsc`, a production build, `pip-audit`, `npm audit`, gitleaks over the whole
history and Semgrep with the OWASP rules. The Docker images are built on
every PR and published only from `main`.

## Further reading

- [Security](security.md): threat model and the OWASP Top 10 mapping.
- [Integrations](integrations.md): Fatture in Cloud, YouSign, Resend, Web Push.
- [Deployment](deployment.md): how the real instance is hosted and updated.
- [Architecture decision records](adr/README.md).
