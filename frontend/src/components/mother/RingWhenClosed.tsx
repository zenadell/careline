"use client";

import { useEffect, useState } from "react";
import type { PhonePortal } from "@/lib/api/actions";
import { errorMessage } from "@/lib/api/errors";
import { AddToHomeScreen } from "./AddToHomeScreen";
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
        {is === "add"
          ? "Your iPhone can ring also when CareLine is closed. Until then, keep this page open."
          : is === "old"
            ? "This iPhone can only ring while CareLine is open. Update it to iOS 16.4 or newer, then it also rings when CareLine is closed."
            : is === "blocked"
              ? "This phone does not let CareLine ring when it is closed. Allow notifications for CareLine in your phone's settings, or keep this page open."
              : "Let CareLine ring this phone, also when this page is closed."}
      </p>
      {is === "add" && (
        <AddToHomeScreen
          then={`${portal === "mother" ? "Sign in there" : "Sign in there, or paste a new link from her"}, then press “Yes, ring this phone”.`}
        />
      )}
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
