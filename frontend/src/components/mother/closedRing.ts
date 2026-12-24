import { ringKey, ringThisPhone, type PhonePortal } from "@/lib/api/actions";

/** Ringing this phone while the CareLine page is closed: a notification, shown by public/sw.js. The backend sends it (services/push.py). */

/** `iphone`: Safari rings no website that is closed. `no`: this browser cannot, or the page has no secure address. */
export type ClosedRing = "on" | "off" | "blocked" | "iphone" | "no";

const can = () => window.isSecureContext && "serviceWorker" in navigator && "PushManager" in window && "Notification" in window;

const bytes = (text: string) => Uint8Array.from(atob(text.replace(/-/g, "+").replace(/_/g, "/")), (c) => c.charCodeAt(0));

async function tell(portal: PhonePortal, sub: PushSubscription, show: boolean) {
  const { endpoint, keys } = sub.toJSON();
  if (!endpoint || !keys) throw new Error("This browser cannot be rung.");
  await ringThisPhone(portal, { endpoint, p256dh: keys.p256dh, auth: keys.auth, show });
}

/** Is it on? If it is, the backend hears it again: this may be a new sign-in on the same phone. */
export async function closedRing(portal: PhonePortal): Promise<ClosedRing> {
  if (!can()) return /iPhone|iPad|iPod/.test(navigator.userAgent) ? "iphone" : "no";
  if (Notification.permission === "denied") return "blocked";
  const sub = await (await navigator.serviceWorker.register("/sw.js")).pushManager.getSubscription();
  if (Notification.permission !== "granted" || !sub) return "off";
  await tell(portal, sub, false);
  return "on";
}

/** Needs a press on a button: browsers ask the person only then. One notification comes at once, so they see how it looks. */
export async function ringWhenClosed(portal: PhonePortal): Promise<ClosedRing> {
  if ((await Notification.requestPermission()) !== "granted") return Notification.permission === "denied" ? "blocked" : "off";
  await navigator.serviceWorker.register("/sw.js");
  const { pushManager } = await navigator.serviceWorker.ready;
  const { key } = await ringKey(portal);
  await (await pushManager.getSubscription())?.unsubscribe(); // it may have been made for another key
  await tell(portal, await pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: bytes(key) }), true);
  return "on";
}

/** The page is open and rings by itself now. */
export async function clearNotifications() {
  if (!can()) return;
  const shown = await (await navigator.serviceWorker.getRegistration("/sw.js"))?.getNotifications({ tag: "careline" });
  shown?.forEach((n) => n.close());
}
