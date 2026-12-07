# 0017. Quality gates and supply chain defences

Status: accepted

## Decision

Every pull request must pass:

- Backend: `uv sync --locked`, ruff (lint and format, bandit rules
  included), pytest against a real PostgreSQL 17, `alembic check`,
  `pip-audit`.
- Frontend: `npm ci`, ESLint, `tsc`, production build,
  `npm audit --omit=dev`.
- gitleaks on the whole history, Semgrep with the OWASP Top 10 rules.
- Docker builds of both images.

Supply chain: lock files everywhere, a 7-day quarantine for new versions (uv
`exclude-newer`, Dependabot `cooldown`), GitHub Actions pinned by commit SHA,
a read-only workflow token, gitleaks downloaded from the release and checked
against its checksum. Dependabot groups minor updates weekly; major versions
come one per pull request and are assessed individually.

A pre-commit hook runs gitleaks and ruff before code leaves the machine.

## Alternatives

- CodeQL: excellent, but not free on private repositories. Semgrep covers
  Python, TypeScript and Next.js at no cost.
