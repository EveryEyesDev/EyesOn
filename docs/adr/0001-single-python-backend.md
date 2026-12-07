# 0001. A single Python backend; Next.js is only the UI

Status: accepted

## Context

The interface wanted Next.js; the core of the product (reading invoice text,
attributing lines to centers, reconciliation, projections) is data work that
Python does well. The obvious risk is ending up with two applications writing
to the same database, each with its own idea of the schema.

## Decision

FastAPI owns the data: SQLAlchemy models, Alembic migrations, business rules
and every integration. Next.js never connects to the database; it renders
pages and calls the backend. The browser reaches the backend only through
Next.js, which rewrites `/api/*`, so everything is same-origin: the session
cookie stays `HttpOnly` and there is no CORS configuration to get wrong.

## Alternatives

- Next.js with its own ORM plus Python reading the same database: two schema
  definitions that drift apart sooner or later.
- Everything in TypeScript: possible, but fuzzy text matching and the
  parsing work are more comfortable in Python.

## Consequences

Two languages to maintain, with a clear boundary. Server components pay one
extra hop to the backend, which is cheap when both run on the same host.
