# 0016. Frontend on the same VPS, behind Caddy

Status: accepted

## Context

On Vercel's free tier the project was paused for exceeding the monthly CPU
allowance of server functions. In this app every page and every `/api` call
goes through the Next.js server, so this is normal usage, not a bug.

## Decision

The frontend runs on the existing VPS as a Next.js standalone container,
with a memory limit. Caddy in front handles TLS for both domains, redirects
`www`, and only exposes `/api/*` on the API domain. The frontend still calls
the backend through its public domain, so the backend configuration did not
change. The container health check uses a liveness endpoint that does not
touch the database, so Neon can scale to zero. Security updates reboot the
server at night only when required.

## Alternatives

- Vercel Pro: the fastest fix and the highest cost; compute stays metered.
- Railway: similar cost, usage-based, more configuration to change.

## Consequences

One machine to watch instead of two providers. Switching back to Vercel only
needs an environment variable.
