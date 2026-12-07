# 0005. Content-Security-Policy with a per-request nonce

Status: accepted

## Context

CSP is the main defence against XSS. Next.js needs inline scripts, so the
choice is between `'unsafe-inline'`, which defeats the purpose, and a nonce
generated on every request.

## Decision

`apps/web/src/proxy.ts` builds the policy with a fresh nonce on every
request: `script-src 'self' 'nonce-…' 'strict-dynamic'`, styles by nonce,
`frame-ancestors 'none'`, `object-src 'none'`, `form-action 'self'`,
`upgrade-insecure-requests` in production. All pages are rendered per
request, since a page built ahead of time cannot carry a future nonce. The
static headers (HSTS, `nosniff`, Referrer-Policy, Permissions-Policy) live
in `next.config.ts`.

A consequence that shaped the UI: inline `style` attributes are blocked, so
charts are SVG with geometry in attributes, and the few runtime positions
(tooltips) are set from JavaScript through `element.style`, which CSP
allows.

## Alternatives

- `'unsafe-inline'`: simpler and allows static pages, but an XSS would run
  freely. Not acceptable with billing data.
- Script hashes: still experimental in Next.js.

## Consequences

Every page is rendered on the server. For an app behind login that was true
anyway.
