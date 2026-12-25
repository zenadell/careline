"use client";

import { usePathname, useRouter } from "next/navigation";
import { useEffect } from "react";
import { ringingCall } from "@/lib/api/actions";
import { clearNotifications, tappedToAnswer } from "./closedRing";
import { onTime, readyToRing } from "./ringing";

/**
 * Makes the mother's screen ring. On her normal pages it opens the incoming-call screen when the
 * clinic calls; on that screen it goes back home when the call stops ringing.
 */
export function RingWatcher() {
  const router = useRouter();
  const onCallScreen = usePathname() === "/mother/call/incoming";
  useEffect(readyToRing, []);
  useEffect(() => void clearNotifications().catch(() => {}), [onCallScreen]);
  useEffect(() => {
    let live = true;
    let answers = false;
    const check = async () => {
      try {
        const { ringing, nurse } = await ringingCall("mother");
        if (!live) return;
        const tapped = await tappedToAnswer(); // asked also when it is over: the tap was for that call, and not for the next one
        const by = nurse ? "?by=nurse" : "";
        if (ringing && tapped) {
          answers = true;
          router.replace(`/mother/call/active${by}`);
        } else if (live && !answers && ringing !== onCallScreen) router.push(ringing ? `/mother/call/incoming${by}` : "/mother");
      } catch {
        /* offline or signed out: try again on the next tick */
      }
    };
    void check();
    const stop = onTime(2500, check);
    return () => {
      live = false;
      stop();
    };
  }, [router, onCallScreen]);
  return null;
}
