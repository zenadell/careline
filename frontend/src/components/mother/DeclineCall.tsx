"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { declineCall, type PhonePortal } from "@/lib/api/actions";

/** `onDone` replaces going back to her home page. */
export function DeclineCall({ portal = "mother", onDone }: { portal?: PhonePortal; onDone?: () => void }) {
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  return (
    <button
      type="button"
      aria-label="Decline call"
      disabled={busy}
      onClick={async () => {
        setBusy(true);
        await declineCall(portal).catch(() => {}); // already stopped ringing: nothing to decline
        if (onDone) onDone();
        else router.replace("/mother");
      }}
      className="w-[72px] h-[72px] rounded-full bg-[#C62828] text-white text-3xl flex items-center justify-center shadow-lg transition-transform duration-surface-enter hover:scale-105"
    >
      <i className="bi bi-telephone-x-fill" aria-hidden="true" />
    </button>
  );
}
