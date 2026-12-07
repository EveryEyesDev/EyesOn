// The app's service worker (ADR-0012). It does only two things: it shows push
// notifications and, on tap, opens the right page. No page caching: the data
// is confidential and must always come fresh from the server.

self.addEventListener("push", (event) => {
  if (!event.data) return;
  let message;
  try {
    message = event.data.json();
  } catch {
    return;
  }
  event.waitUntil(
    self.registration.showNotification(String(message.title || "EyesOn"), {
      body: String(message.body || ""),
      icon: "/icons/icon-192.png",
      badge: "/icons/icon-192.png",
      lang: "it",
      data: { url: message.url },
    }),
  );
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  // App pages only: an external address in the message is not opened.
  const url = event.notification.data && event.notification.data.url;
  const path = typeof url === "string" && url.startsWith("/") && !url.startsWith("//") ? url : "/";
  event.waitUntil(
    self.clients.matchAll({ type: "window", includeUncontrolled: true }).then((windows) => {
      // If the app is already open, that window is used.
      for (const client of windows) {
        if ("focus" in client) {
          client.navigate(path);
          return client.focus();
        }
      }
      return self.clients.openWindow(path);
    }),
  );
});
