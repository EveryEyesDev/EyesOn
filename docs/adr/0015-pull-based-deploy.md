# 0015. Pull-based deployment with automatic rollback

Status: accepted

## Context

Pushing to the server from CI needs a key with access to it, stored on
GitHub, and an open SSH port.

## Decision

CI publishes images to ghcr.io only after a merge to main with all checks
green. On the server, a systemd timer runs `deploy/update.sh` every five
minutes: it pulls the repository (read-only deploy key) and the images
(`read:packages` token), and restarts what changed. Migrations run on
container start. If the new version is not healthy within three minutes,
the previous image comes back and the faulty one is recorded so it is not
retried. A running invoice import postpones the update.

## Consequences

Up to five minutes between merge and production. Nothing outside the server
can change it.
