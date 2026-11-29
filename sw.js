const CACHE_NAME = "skyplus-shell-v6";
const SHELL_FILES = ["/", "/manifest.json", "/icon.svg", "/icon-512.png"];

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches.open(CACHE_NAME).then((cache) => cache.addAll(SHELL_FILES))
  );
  self.skipWaiting();
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys().then((keys) =>
      Promise.all(keys.filter((k) => k !== CACHE_NAME).map((k) => caches.delete(k)))
    ).then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", (event) => {
  const url = new URL(event.request.url);
  if (url.pathname.startsWith("/api/")) {
    event.respondWith(fetch(event.request, { cache: "no-store" }));
    return;
  }
  event.respondWith(
    fetch(event.request).catch(() => caches.match(event.request))
  );
});

/* -------------------------------------------------------------
   Background Push & Weather Alert Notifications
------------------------------------------------------------- */
self.addEventListener("push", (event) => {
  let data = {
    title: "🌤️ SkyPlus Weather Alert",
    body: "Significant weather changes or emergency warnings detected.",
  };
  if (event.data) {
    try {
      data = event.data.json();
    } catch {
      data.body = event.data.text();
    }
  }

  const options = {
    body: data.body,
    icon: "/icon.svg",
    badge: "/icon.svg",
    vibrate: [250, 100, 250],
    tag: "skyplus-weather-alert",
    renotify: true,
    data: { url: "/" },
    actions: [
      { action: "explore", title: "View Forecast & Radar" }
    ]
  };

  event.waitUntil(self.registration.showNotification(data.title, options));
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  event.waitUntil(
    clients.matchAll({ type: "window", includeUncontrolled: true }).then((clientList) => {
      for (const client of clientList) {
        if ("focus" in client) return client.focus();
      }
      if (clients.openWindow) return clients.openWindow("/");
    })
  );
});

self.addEventListener("message", (event) => {
  if (event.data && event.data.type === "TRIGGER_ALERT_NOTIFICATION") {
    const title = event.data.title || "🚨 Severe Weather Alert";
    const body = event.data.body || "High hazard detected in your location.";
    self.registration.showNotification(title, {
      body: body,
      icon: "/icon.svg",
      badge: "/icon.svg",
      vibrate: [300, 150, 300],
      tag: "skyplus-severe-hazard",
      renotify: true,
      data: { url: "/" }
    });
  }
});
