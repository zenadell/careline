"use client";

import { useEffect, useState } from "react";
import type { PhonePortal } from "@/lib/api/actions";
import { errorMessage } from "@/lib/api/errors";
import { closedRing, ringWhenClosed, type ClosedRing } from "./closedRing";

/** Asks once whether CareLine may ring this phone while the page is closed. After a yes the mother's home does not mention it any more. */
export function RingWhenClosed({ portal, quietWhenOn = false }: { portal: PhonePortal; quietWhenOn?: boolean }) {
  const [is, setIs] = useState<ClosedRing | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let live = true;
    closedRing(portal).then(
      (now) => live && setIs(now),
      () => live && setIs("no"),
    );
    return () => {
      live = false;
    };
  }, [portal]);

  if (is === null || is === "no" || (is === "on" && quietWhenOn)) return null;
  if (is === "on") {
    return (
      <p className="text-body-md text-on-surface flex items-center gap-2">
        <i className="bi bi-bell-fill text-primary" aria-hidden="true" /> This phone rings also when this page is closed.
      </p>
    );
  }
  return (
    <section className="w-full max-w-md p-gutter-md rounded-[24px] bg-surface-card cl-soft-shadow border border-outline-variant/60 text-left flex flex-col gap-3">
      <p className="text-body-md text-on-surface">
        {is === "iphone"
          ? "On an iPhone, keep this page open. An iPhone does not ring for a page that is closed."
          : is === "blocked"
            ? "This phone does not let CareLine ring when the page is closed. Allow notifications for this site in your browser's settings, or keep this page open."
            : "Let CareLine ring this phone, also when this page is closed."}
      </p>
      {is === "off" && (
        <button
          type="button"
          disabled={busy}
          onClick={async () => {
            setBusy(true);
            setError(null);
            try {
              setIs(await ringWhenClosed(portal));
            } catch (e) {
              setError(errorMessage(e));
            }
            setBusy(false);
          }}
          className="self-start inline-flex items-center gap-2 min-h-12 px-gutter-md rounded-full bg-primary text-on-primary font-label text-label-lg disabled:opacity-60"
        >
          <i className="bi bi-bell-fill" aria-hidden="true" /> {busy ? "One moment…" : "Yes, ring this phone"}
        </button>
      )}
      {error && <p role="alert" className="text-body-md text-critical">{error}</p>}
    </section>
  );
}
