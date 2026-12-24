"use client";

import { usePathname, useRouter } from "next/navigation";
import { useEffect } from "react";
import { ringingCall } from "@/lib/api/actions";
import { clearNotifications } from "./closedRing";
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
    const check = async () => {
      try {
        const { ringing, nurse } = await ringingCall("mother");
        if (live && ringing !== onCallScreen) router.push(!ringing ? "/mother" : nurse ? "/mother/call/incoming?by=nurse" : "/mother/call/incoming");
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
