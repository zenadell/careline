"use client";

import { useEffect, useState } from "react";
import { closedRing, ringWhenClosed, type ClosedRing } from "@/components/mother/closedRing";
import { Icon } from "@/components/ui/Icon";
import { button } from "@/components/ui/button";
import { errorMessage } from "@/lib/api/errors";

/** Asks once whether this computer or phone may ring for a woman in danger while nobody looks at CareLine. After a yes it is gone. */
export function RingHere() {
  const [is, setIs] = useState<ClosedRing | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => {
    let live = true;
    closedRing("hospital").then((now) => live && setIs(now), () => {});
    return () => {
      live = false;
    };
  }, []);
  if (is !== "off" && is !== "blocked" && is !== "add") return null;
  return (
    <section className="cl-card !rounded-3xl p-5 flex flex-wrap items-center gap-gutter-md border-2 border-critical/30">
      <span className="w-12 h-12 rounded-full bg-critical-container text-on-critical-container flex items-center justify-center shrink-0">
        <Icon name="notifications_active" size={24} />
      </span>
      <p className="flex-1 min-w-60 text-body-md text-on-surface">
        {is === "off"
          ? "When a patient is in danger, CareLine rings a nurse. Let it ring this device too while CareLine is closed."
          : is === "blocked"
            ? "This browser does not let CareLine ring while it is closed. Allow notifications next to the address, so that a patient in danger is not missed."
            : "This iPhone can ring for a patient in danger while CareLine is closed: press Share, then “Add to Home Screen”, and sign in there."}
        {error && <span role="alert" className="block text-critical">{error}</span>}
      </p>
      {is === "off" && (
        <button
          type="button"
          disabled={busy}
          className={button.primary}
          onClick={async () => {
            setBusy(true);
            setError("");
            try {
              setIs(await ringWhenClosed("hospital"));
            } catch (e) {
              setError(errorMessage(e));
            }
            setBusy(false);
          }}
        >
          {busy ? "One moment…" : "Yes, ring here"}
        </button>
      )}
    </section>
  );
}
