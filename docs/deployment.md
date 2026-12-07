# Deployment

[Italiano](deployment.it.md)

This page describes how the real instance of EyesOn runs in production, why
it ended up this way, and how to reproduce it. Domains are replaced with
`example.com`.

## Where it runs today

```mermaid
flowchart LR
    user["Users<br/>(browser / PWA)"]
    subgraph vps["VPS, AWS Lightsail Frankfurt, 2 GB"]
        caddy["Caddy<br/>TLS, routing"]
        web["web<br/>Next.js standalone"]
        core["core<br/>FastAPI + uvicorn"]
        timers["systemd timers<br/>update every 5 min<br/>notifications at 8:00"]
    end
    neon[("Neon PostgreSQL 17<br/>Frankfurt")]
    ghcr["ghcr.io<br/>images"]
    gh["GitHub Actions"]

    user -- "https://example.com" --> caddy
    user -. "https://api.example.com" .-> caddy
    caddy --> web
    caddy --> core
    web -- "https://api.example.com/api/*" --> caddy
    core -- "TLS" --> neon
    gh -- "push on main" --> ghcr
    timers -- "pull" --> ghcr
```

- **One small VPS** (Lightsail, 2 GB RAM, Frankfurt) runs three containers
  with Docker Compose: Caddy, the Next.js frontend and the FastAPI backend.
- **Caddy** terminates TLS with Let's Encrypt certificates it renews on its
  own, sends `example.com` to Next.js, redirects `www`, and exposes only
  `/api/*` on `api.example.com`; anything else there is a 404.
- **The database is managed PostgreSQL on Neon**, in the same region. The
  server holds no data at all, only its configuration in a root-only
  `.env`. Losing the server means recreating it, not restoring it.
- **Firewall**: only ports 80 and 443 are open. There is no SSH port exposed
  to the internet; administration goes through the provider's browser-based
  console.

Cost: about 12 USD a month for the VPS, Neon on its free tier (a few
dollars a month on the paid tier if more restore history is needed).

## How it got here

The first version split the stack the way most Next.js tutorials suggest:

1. **Frontend on Vercel, backend on a VPS, database on Neon.** Vercel gave
   preview deployments for free and the backend needed a long-running
   process anyway (an invoice import can take minutes, longer than a
   serverless function is allowed to run).
2. **Region change.** The VPS started in Stockholm because of how the cloud
   account was set up, while Neon in the EU only offers Frankfurt and
   London. Every query paid about 50 ms of round trip and a page makes
   dozens of them. Moving the VPS (and Vercel's functions) to Frankfurt cut
   the status endpoint from roughly 170 ms to 85 ms measured from Italy.
   Rebuilding the server took minutes because it holds no data.
3. **Vercel paused the project.** On the free tier, Vercel meters the CPU
   time of server-side functions, and in this app every page and every
   `/api` call goes through the Next.js server. Normal use went over the
   monthly allowance and the deployment was disabled until the next cycle,
   while backend and database were fine.

The options at that point:

| Option | Monthly cost | Why not / why |
|---|---|---|
| Vercel Pro | about 20 USD on top of the VPS | unblocks immediately, but it is the most expensive and compute is still metered |
| Railway | similar, usage-based | another platform to learn, no fixed IP, cron in UTC, more config to change |
| A cheaper VPS (e.g. Hetzner) | lower | would mean migrating the backend too; possible later, nothing ties the setup to AWS |
| **Next.js on the existing VPS** | 0 extra | chosen: compute is already paid for, same deploy pipeline as the backend |

The frontend now runs as a Next.js "standalone" build in its own container,
with a 768 MB memory limit so that a runaway process restarts the container
and not the machine. It still calls the backend through its public domain,
exactly as it did from Vercel, so the backend configuration (allowed hosts,
allowed origins) did not change at all.

A detail that mattered for cost: Docker's health check used to call
`/api/health`, which queries the database. Every 30 seconds that kept Neon
from ever scaling to zero (about 180 compute-hours a month against 100 on
the free tier). The container health check now calls `/api/health/live`,
which does not touch the database; the migrations that run on every start
already prove the database is reachable.

## The pipeline

```
pull request ──► CI: tests, lint, types, audits, gitleaks, Semgrep
                 └─► build both Docker images (not published)

merge to main ─► same checks ─► images pushed to ghcr.io (tag main + sha)

every 5 min ───► server: deploy/update.sh
                 ├─ git pull (compose, Caddyfile, reboot policy)
                 ├─ docker compose pull core / web
                 ├─ new image? FIC import running? ─► wait for next run
                 ├─ docker compose up --wait (3 min)
                 └─ not healthy? ─► retag previous image, mark the new one
                                    as discarded, bring the old one back
```

**Pull, not push** (ADR-0015). GitHub never connects to the server: there is
no deploy key on GitHub and no SSH port to reach. The server reads the
repository with a read-only deploy key and pulls images with a token that
can only `read:packages`.

**Migrations run on container start**, before uvicorn. If one fails the
container never becomes healthy, the update script rolls back to the
previous image and records the faulty one in `discarded-<service>`, so the
timer does not keep retrying it until a newer image is published.

**Imports are not interrupted.** A Fatture in Cloud import of a full year can
take a few minutes. `update.sh` asks the running backend
(`python -m app.cli import-running`) and postpones the restart if an import
is in progress. On start, the backend closes any import left "running" by a
crash so a new one can start immediately.

**The script survives its own update.** Everything in `update.sh` lives in a
`main()` function called on the last line, because `git pull` may rewrite
the file while the shell is executing it.

**Operating system updates.** `unattended-upgrades` installs security updates
daily; when one needs a reboot (`/var/run/reboot-required`), the server
reboots at 3:30, when nobody uses the app. Docker brings the containers back
(`restart: unless-stopped`).

## Container hardening

Both application containers run with:

- a non-root user (`uid 10001`);
- `read_only: true` and a `tmpfs` only where writing is needed (`/tmp`, the
  Next.js cache);
- `cap_drop: [ALL]` and `no-new-privileges`;
- no published ports: only Caddy publishes 80/443, the others are reachable
  on Docker's internal network.

Images are multi-stage: the final backend image contains the virtualenv and
the code, not uv or build tools; the final frontend image contains the
standalone server and static files, not the sources or `node_modules`.

## Setting up a new server

1. Create an Ubuntu VPS, open only 80 and 443, point the DNS of
   `api.example.com` to it.
2. As root: clone the repository into `/opt/eyeson/repo` with a read-only
   deploy key, then run `sh /opt/eyeson/repo/deploy/setup.sh`. It installs
   Docker, the reboot policy, the systemd timers, and creates `.env` from
   `deploy/env.production.example` with a fresh `ENCRYPTION_KEY`.
3. Log Docker in to `ghcr.io` with a token that has only `read:packages`.
4. Fill in `/opt/eyeson/.env`: `DATABASE_URL` (Neon connection string with
   `postgresql+psycopg://` and `sslmode=require`), domains, integration keys.
   Keep a copy of `ENCRYPTION_KEY` in a password manager: without it the
   encrypted secrets cannot be read.
5. `docker compose up -d`, then create the first admin:
   `docker compose exec core python -m app.cli create-admin --email ... --name ...`.
6. When the DNS of `example.com` points to the server, set `WEB_DOMAIN` and
   `COMPOSE_PROFILES=web`; Caddy requests the certificate on its own.

## Alternative: Vercel for the frontend

Nothing in the code depends on where the frontend runs. To use Vercel
instead, import `apps/web` as a project, set `BACKEND_URL` to the backend's
public URL and leave `COMPOSE_PROFILES` empty on the server. `vercel.json`
pins the functions to Frankfurt, next to the database.
