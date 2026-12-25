import { ringKey, ringThisPhone, type PhonePortal } from "@/lib/api/actions";
import { onIphone } from "./iphone";

/** Ringing this phone while the CareLine page is closed: a notification, shown by public/sw.js. The backend sends it (services/push.py). */

/** `add`: an iPhone, which needs CareLine on its Home Screen first. `old`: it has that, and iOS is older than 16.4. `no`: this browser cannot. */
export type ClosedRing = "on" | "off" | "blocked" | "add" | "old" | "no";

const can = () => window.isSecureContext && "serviceWorker" in navigator && "PushManager" in window && "Notification" in window;

const bytes = (text: string) => Uint8Array.from(atob(text.replace(/-/g, "+").replace(/_/g, "/")), (c) => c.charCodeAt(0));

async function tell(portal: PhonePortal, sub: PushSubscription, show: boolean) {
  const { endpoint, keys } = sub.toJSON();
  if (!endpoint || !keys) throw new Error("This browser cannot be rung.");
  await ringThisPhone(portal, { endpoint, p256dh: keys.p256dh, auth: keys.auth, show });
}

/** Is it on? If it is, the backend hears it again: this may be a new sign-in on the same phone. */
export async function closedRing(portal: PhonePortal): Promise<ClosedRing> {
  const iphone = onIphone();
  if (iphone === "tab") return "add";
  if (!can()) return iphone ? "old" : "no";
  if (Notification.permission === "denied") return "blocked";
  if (Notification.permission !== "granted") return "off"; // at once: on a slow network the next line takes seconds
  const sub = await (await navigator.serviceWorker.register("/sw.js")).pushManager.getSubscription();
  if (!sub) return "off";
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

/** They tapped "Tap to answer" a moment ago, so the call is taken without asking again. Only once: the next call rings. */
export async function tappedToAnswer(): Promise<boolean> {
  try {
    const kept = await caches.open("careline");
    const at = await kept.match("/tapped");
    if (!at) return false;
    await kept.delete("/tapped");
    return Date.now() - Number(await at.text()) < 60_000;
  } catch {
    return false; // no such storage in this browser: it rings as always
  }
}

/** The page is open and rings by itself now. */
export async function clearNotifications() {
  if (!can()) return;
  const shown = await (await navigator.serviceWorker.getRegistration("/sw.js"))?.getNotifications();
  shown?.forEach((n) => n.close());
}
