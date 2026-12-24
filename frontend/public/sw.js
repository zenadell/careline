/* Rings this phone while the CareLine page is closed. The message says only that CareLine calls: a locked phone shows it to everybody. */
const SAYS = {
  ringing: { title: "📞 CareLine is calling", body: "Tap to answer.", requireInteraction: true, vibrate: [400, 200, 400, 200, 400, 200, 400] },
  answered: { title: "This call is answered", body: "Somebody has picked up on another phone.", renotify: false, silent: true },
  missed: { title: "You missed a call from CareLine", body: "Tap to see what is needed." },
  ready: { title: "CareLine can ring this phone", body: "It works like this when CareLine calls and the page is closed." },
};

self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (e) => e.waitUntil(self.clients.claim()));

self.addEventListener("push", (e) => {
  const { kind = "ringing", portal } = e.data?.json() ?? {};
  const url = portal === "family" ? "/family" : "/mother";
  e.waitUntil(
    (async () => {
      const open = await self.clients.matchAll({ type: "window" });
      // The page is in front: it rings by itself, and they see how the call ends. (Browsers allow a silent message then.)
      if (kind !== "ready" && open.some((c) => c.visibilityState === "visible" && new URL(c.url).pathname.startsWith(url))) {
        return (await self.registration.getNotifications({ tag: "careline" })).forEach((n) => n.close());
      }
      await self.registration.showNotification(SAYS[kind].title, { renotify: true, ...SAYS[kind], tag: "careline", icon: "/icon-192.png", badge: "/icon-192.png", data: { url } });
    })(),
  );
});

self.addEventListener("notificationclick", (e) => {
  e.notification.close();
  const { url } = e.notification.data;
  e.waitUntil(
    (async () => {
      const open = await self.clients.matchAll({ type: "window" });
      const page = open.find((c) => new URL(c.url).pathname.startsWith(url));
      return page ? page.focus() : self.clients.openWindow(url);
    })(),
  );
});
