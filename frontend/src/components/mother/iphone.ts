import { useSyncExternalStore } from "react";

/** `tab`: CareLine is open in a browser on an iPhone. `app`: it was opened from the icon on the Home Screen, which has its own sign-in. */
export type OnIphone = "tab" | "app" | null;

export function onIphone(): OnIphone {
  // An iPad calls itself a Mac, but a Mac has no touch screen.
  if (!/iPhone|iPad|iPod/.test(navigator.userAgent) && !(/Macintosh/.test(navigator.userAgent) && navigator.maxTouchPoints > 1)) return null;
  return matchMedia("(display-mode: standalone)").matches || (navigator as { standalone?: boolean }).standalone ? "app" : "tab";
}

const never = () => () => {};
export const useOnIphone = (): OnIphone => useSyncExternalStore(never, onIphone, () => null);
