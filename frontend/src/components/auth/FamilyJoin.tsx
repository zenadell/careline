"use client";

import Link from "next/link";
import { useState } from "react";
import { joinFamily } from "@/lib/api/actions";
import { errorMessage } from "@/lib/api/errors";
import { openFresh } from "@/lib/openFresh";
import { AuthButton } from "./AuthField";

/** Behind the link she sent. It needs one press, because WhatsApp and others open every link once by themselves to show a preview. */
export function FamilyJoin() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  return (
    <form
      className="w-full flex flex-col gap-4"
      onSubmit={async (e) => {
        e.preventDefault();
        setBusy(true);
        setError(null);
        try {
          const token = window.location.hash.slice(1);
          if (token.length < 20) throw new Error("This link is not complete. Open it again from her message, or ask her to send a new one.");
          await joinFamily(token);
          await openFresh("/family");
        } catch (err) {
          setError(errorMessage(err));
          setBusy(false);
        }
      }}
    >
      {error && <p role="alert" className="p-3 rounded-2xl text-body-md bg-critical-container text-on-critical-container">{error}</p>}
      <p className="text-body-md text-on-surface">If she is in danger and cannot get to a hospital by herself, CareLine rings this phone and tells you where to take her.</p>
      <AuthButton busy={busy} icon="favorite">{busy ? "One moment…" : "Yes, ring me if she needs help"}</AuthButton>
      <p className="text-body-md text-text-secondary text-center">
        Joined before?{" "}
        <Link href="/family/login" className="font-semibold text-primary underline-offset-4 hover:underline">Sign in with your number</Link>
      </p>
    </form>
  );
}
