/* Service worker: shows Web Push notifications even when no app tab is open, and opens the app on click.
   Payload (from the server): {title, body, url, tag}. The tag de-duplicates a retried message on the device. */
self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (event) => event.waitUntil(self.clients.claim()));

self.addEventListener("push", (event) => {
  let data = {};
  try { data = event.data ? event.data.json() : {}; } catch { data = { title: "Exam notification", body: event.data ? event.data.text() : "" }; }
  const title = data.title || "Exam notification";
  
  // Show notification with red badge
  event.waitUntil(
    self.registration.showNotification(title, {
      body: data.body || "",
      tag: data.tag || undefined,
      data: { url: data.url || "/" },
      renotify: false,
      badge: "/brand/icon-192.png",
      icon: "/brand/icon-192.png",
      requireInteraction: true, // Keeps notification visible until user interacts
      vibrate: [200, 100, 200], // Vibration pattern for mobile
    }).then(() => {
      // Notify all open clients about the push
      return self.clients.matchAll({ type: "window", includeUncontrolled: true }).then(clients => {
        clients.forEach(client => {
          client.postMessage({
            type: "PUSH_RECEIVED",
            title: data.title,
            body: data.body,
            url: data.url
          });
        });
      });
    })
  );
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  const url = (event.notification.data && event.notification.data.url) || "/";
  event.waitUntil((async () => {
    const all = await self.clients.matchAll({ type: "window", includeUncontrolled: true });
    for (const c of all) { if ("focus" in c) { c.navigate(url); return c.focus(); } }
    return self.clients.openWindow(url);
  })());
});
