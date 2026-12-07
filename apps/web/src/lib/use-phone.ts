import { useSyncExternalStore } from "react";

// Below 768 px: the same threshold as the phone cards (mobile-rows.tsx) and the
// row charts (ADR-0023).
const PHONE = "(max-width: 767px)";

function subscribe(onChange: () => void) {
  const query = window.matchMedia(PHONE);
  query.addEventListener("change", onChange);
  return () => query.removeEventListener("change", onChange);
}

// True if the screen is a phone's. On the server (no screen) it is false: the
// components using it show the desktop version until the page starts in the
// browser.
export function usePhone(): boolean {
  return useSyncExternalStore(
    subscribe,
    () => window.matchMedia(PHONE).matches,
    () => false,
  );
}
