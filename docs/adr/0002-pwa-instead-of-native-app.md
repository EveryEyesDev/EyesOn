# 0002. An installable PWA instead of a native app

Status: accepted

## Context

The app has to work on desktop and phone, and phones need notifications.

## Decision

The Next.js app is also a PWA: a web manifest, icons (including a maskable
one for Android), and a service worker that only handles push notifications.
It installs on the Home screen, opens full screen and receives Web Push on
Android and on iOS 16.4+ once installed.

The service worker caches no pages. The data is confidential and must always
come fresh from the server; working offline is not a requirement for an
office tool.

## Alternatives

- React Native or Expo: a second UI to write and maintain, store reviews,
  release cycles. Store presence was not needed. If it ever is, a native app
  can use the same API.

## Consequences

One codebase for every device. Some phone features (camera for the QR login)
go through browser permissions instead of native APIs.
