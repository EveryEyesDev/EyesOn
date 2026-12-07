import { useSyncExternalStore } from "react";

const subscribe = () => () => {};

// True only once the page's JavaScript has started in the browser.
//
// It is for password forms: until the JavaScript is ready, a submit would send
// the form "the old way" and the password would end up in the page URL. With
// this flag the button stays disabled until then (and the forms have
// method="post" anyway as a second defence).
//
// useSyncExternalStore returns the third value (false) when the page is
// rendered on the server, the second (true) in the browser.
export function useHydrated(): boolean {
  return useSyncExternalStore(
    subscribe,
    () => true,
    () => false,
  );
}
