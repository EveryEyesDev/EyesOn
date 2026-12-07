# 0014. Hosting: a small VPS and managed PostgreSQL

Status: accepted

## Context

Few users, a tight budget, a backend that needs a long-running process, and
data that must be backed up properly.

## Decision

- A 2 GB VPS (AWS Lightsail) running Docker Compose.
- PostgreSQL on Neon, in the same region (Frankfurt), with its backups and
  point-in-time restore. The VPS stores no data.
- The frontend first ran on Vercel; see ADR-0016 for why it moved.

## Alternatives

- EC2 plus RDS: two to three times the cost; RDS alone costs as much as the
  whole VPS.
- PostgreSQL on the VPS: free, but backups would be our job and a lost disk
  could lose a day of data.

## Consequences

The server can be recreated from scratch in minutes. The database region
drives the server region: every query crosses the network.
