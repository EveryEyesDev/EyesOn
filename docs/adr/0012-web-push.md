# 0012. Standard Web Push without a third-party service

Status: accepted

## Context

Users want to know about expiring spots, signed contracts and payments
without opening the app.

## Decision

Standard Web Push: messages encrypted with the browser's keys (RFC 8291,
`http-ece`) and requests signed with a VAPID key (RFC 8292, `py-vapid`).
Notification types are chosen per user; daily ones go out at 8 from a
systemd timer, event ones immediately. Subscription endpoints are restricted
to the known push services to prevent SSRF. Logging out unsubscribes the
device. A push is also sent to the user's other devices on every new login.

## Alternatives

- `pywebpush`: does the same with many more dependencies, and reads the key
  from a file if the value happens to match a file name.
- Firebase Cloud Messaging, OneSignal: another external service holding user
  data.

## Consequences

About fifty lines of code on top of two small libraries, all tested.
