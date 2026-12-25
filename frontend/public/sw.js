/* Rings this phone while the CareLine page is closed. The message says only that CareLine calls: a locked phone shows it to everybody. */
const SAYS = {
  ringing: { title: "📞 CareLine is calling", body: "Tap to answer.", requireInteraction: true, vibrate: [400, 200, 400, 200, 400, 200, 400] },
  answered: { title: "This call is answered", body: "Somebody has picked up on another phone.", renotify: false, silent: true },
  missed: { title: "You missed a call from CareLine", body: "Tap to see what is needed." },
  ready: { title: "CareLine can ring this phone", body: "It works like this when CareLine calls and the page is closed." },
};

// Safari (every browser on an iPhone too) takes its yes back when a message comes and nothing is shown, and it rings only for a new notification.
const SAFARI = !/Chrome|Chromium|Firefox/.test(navigator.userAgent);
const closeAll = async () => (await self.registration.getNotifications()).forEach((n) => n.close());
// An iPhone lets a page make no sound before it has been touched. Then the sound of the notification is all they hear.
const isHeard = (page) =>
  new Promise((tell) => {
    const { port1, port2 } = new MessageChannel();
    port1.onmessage = (e) => tell(e.data === true);
    setTimeout(() => tell(false), 500);
    page.postMessage("can you be heard?", [port2]);
  });

self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (e) => e.waitUntil(self.clients.claim()));

self.addEventListener("push", (e) => {
  const { kind = "ringing", portal } = e.data?.json() ?? {};
  const url = portal === "family" ? "/family" : "/mother";
  e.waitUntil(
    (async () => {
      const open = await self.clients.matchAll({ type: "window", includeUncontrolled: true });
      // The page is in front: it rings by itself, and they see how the call ends. (Other browsers allow a silent message then.)
      const front = kind !== "ready" && open.find((c) => c.visibilityState === "visible" && new URL(c.url).pathname.startsWith(url));
      const inFront = front && (!SAFARI || kind !== "ringing" || (await isHeard(front)));
      if (inFront || SAFARI) await closeAll();
      if (inFront && !SAFARI) return;
      const tag = SAFARI ? `careline-${Date.now()}` : "careline";
      await self.registration.showNotification(SAYS[kind].title, { renotify: true, ...SAYS[kind], tag, icon: "/icon-192.png", badge: "/icon-192.png", data: { url, kind } });
      if (inFront) await closeAll();
    })(),
  );
});

self.addEventListener("notificationclick", (e) => {
  e.notification.close();
  const { url, kind } = e.notification.data;
  e.waitUntil(
    (async () => {
      // "Tap to answer": the page takes the call at once (components/mother/closedRing.ts). It is left here for the page, because
      // an iPhone opens the icon's own page, whatever address it is given.
      if (kind === "ringing") await (await caches.open("careline")).put("/tapped", new Response(String(Date.now())));
      const open = await self.clients.matchAll({ type: "window", includeUncontrolled: true });
      const page = open.find((c) => new URL(c.url).pathname.startsWith(url));
      return page ? page.focus() : self.clients.openWindow(url);
    })(),
  );
});
