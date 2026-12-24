"use client";

import Link from "next/link";
import { useState, useSyncExternalStore } from "react";
import { AddToHomeScreen } from "@/components/mother/AddToHomeScreen";
import { useOnIphone } from "@/components/mother/iphone";
import { joinFamily } from "@/lib/api/actions";
import { errorMessage } from "@/lib/api/errors";
import { openFresh } from "@/lib/openFresh";
import { AuthButton, AuthField } from "./AuthField";
import { useStraightIn } from "./useStraightIn";

const secretIn = (link: string) => /#([\w-]{20,100})/.exec(link)?.[1];

function onHashChange(changed: () => void) {
  addEventListener("hashchange", changed);
  return () => removeEventListener("hashchange", changed);
}

/**
 * Behind the link she sent. It needs one press, because WhatsApp and others open every link once by themselves to show a preview.
 * On an iPhone CareLine goes on the Home Screen first: only from there it rings while it is closed, and that CareLine has its own sign-in,
 * so the link must not be used up before. Should the secret get lost on the way there, they can paste the link.
 */
export function FamilyJoin() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [pasted, setPasted] = useState("");
  const [here, setHere] = useState(false); // on an iPhone: join in Safari after all
  const iphone = useOnIphone();
  useStraightIn("family");
  const complete = useSyncExternalStore(onHashChange, () => !!secretIn(window.location.hash), () => true);

  if (iphone === "tab" && complete && !here) {
    return (
      <div className="w-full flex flex-col gap-4">
        <p className="text-body-md text-on-surface">If she is in danger and cannot get to a hospital by herself, CareLine rings this iPhone, also when it is locked. Put CareLine on your Home Screen first:</p>
        <AddToHomeScreen then="Press “Yes, ring me if she needs help” there." />
        <button type="button" onClick={() => setHere(true)} className="text-body-md font-semibold text-primary underline-offset-4 hover:underline">
          Join here instead. Then it rings only while this page is open
        </button>
      </div>
    );
  }
  return (
    <form
      className="w-full flex flex-col gap-4"
      onSubmit={async (e) => {
        e.preventDefault();
        setBusy(true);
        setError(null);
        try {
          const token = secretIn(complete ? window.location.hash : pasted);
          if (!token) throw new Error("This link is not complete. Copy it again from her message, or ask her to send a new one.");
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
      {!complete && (
        <AuthField label="Paste her link or her whole message" value={pasted} onChange={(e) => setPasted(e.target.value)} autoComplete="off" required />
      )}
      <AuthButton busy={busy} icon="favorite">{busy ? "One moment…" : "Yes, ring me if she needs help"}</AuthButton>
      <p className="text-body-md text-text-secondary text-center">
        Joined before?{" "}
        <Link href="/family/login" className="font-semibold text-primary underline-offset-4 hover:underline">Sign in with your number</Link>
      </p>
    </form>
  );
}
