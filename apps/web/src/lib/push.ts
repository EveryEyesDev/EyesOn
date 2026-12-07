// Subscribing the browser to push notifications (ADR-0012). Used by the menu
// button and by logout.

import { send } from "./api";

export type PushConfig = { configured: boolean; public_key: string | null };

// The browser is there but cannot do notifications: on iPhone this happens
// until the app is installed on the Home screen.
export function pushSupported(): boolean {
  return "serviceWorker" in navigator && "PushManager" in window && "Notification" in window;
}

export async function registration(): Promise<ServiceWorkerRegistration> {
  // updateViaCache "none": the browser always checks sw.js on the server again.
  await navigator.serviceWorker.register("/sw.js", { scope: "/", updateViaCache: "none" });
  // The first time, the service worker just registered is not active yet, and
  // subscribing to notifications would fail ("no active Service Worker"): ready
  // waits until it is.
  return navigator.serviceWorker.ready;
}

export async function currentSubscription(): Promise<PushSubscription | null> {
  const existing = await navigator.serviceWorker.getRegistration("/");
  return existing ? existing.pushManager.getSubscription() : null;
}

export async function subscribe(publicKey: string): Promise<string | null> {
  if ((await Notification.requestPermission()) !== "granted") {
    return "Notifiche bloccate: riattivale dalle impostazioni del browser per questo sito.";
  }
  const reg = await registration();
  const subscription = await reg.pushManager.subscribe({
    // Every message must become a visible notification: no silent messages.
    userVisibleOnly: true,
    applicationServerKey: base64UrlToBytes(publicKey),
  });
  const result = await send("POST", "/api/notifications/subscriptions", subscription.toJSON());
  if (result.ok) return null;
  await subscription.unsubscribe();
  return result.message;
}

// Turns notifications off for this browser, on the server and in the browser.
// Logout always calls it: on a shared PC one user's notifications must not
// reach whoever logs in next.
export async function unsubscribe(): Promise<void> {
  if (!pushSupported()) return;
  const subscription = await currentSubscription();
  if (!subscription) return;
  await send("DELETE", "/api/notifications/subscriptions", { endpoint: subscription.endpoint });
  await subscription.unsubscribe();
}

function base64UrlToBytes(value: string): Uint8Array<ArrayBuffer> {
  const base64 = (value + "=".repeat((4 - (value.length % 4)) % 4)).replace(/-/g, "+").replace(/_/g, "/");
  const raw = atob(base64);
  const bytes = new Uint8Array(raw.length);
  for (let i = 0; i < raw.length; i++) bytes[i] = raw.charCodeAt(i);
  return bytes;
}
