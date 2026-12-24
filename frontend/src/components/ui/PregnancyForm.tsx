"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { errorMessage } from "@/lib/api/errors";
import { button, field } from "@/components/ui/button";

export type PregnancyKind = "due" | "period" | "born";

/** One date, and CareLine plans the visits and the calls. For a mother who made her own account, or for her nurse. */
export function PregnancyForm({ onSave, words }: { onSave: (kind: PregnancyKind, day: string) => Promise<unknown>; words: Record<PregnancyKind, string> }) {
  const router = useRouter();
  const [kind, setKind] = useState<PregnancyKind>("due");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  return (
    <form
      className="flex flex-col gap-3 items-start w-full"
      onSubmit={async (e) => {
        e.preventDefault();
        const day = String(new FormData(e.currentTarget).get("day"));
        setBusy(true);
        setError(null);
        try {
          await onSave(kind, day);
          router.refresh();
        } catch (err) {
          setError(errorMessage(err));
          setBusy(false);
        }
      }}
    >
      <label className="w-full flex flex-col gap-1.5 text-body-sm text-text-secondary">
        What do you know?
        <select className={field} value={kind} onChange={(e) => setKind(e.target.value as PregnancyKind)}>
          {(Object.keys(words) as PregnancyKind[]).map((k) => <option key={k} value={k}>{words[k]}</option>)}
        </select>
      </label>
      <label className="w-full flex flex-col gap-1.5 text-body-sm text-text-secondary">
        Date
        <input type="date" name="day" required className={field} />
      </label>
      {error && <p role="alert" className="text-body-sm text-critical">{error}</p>}
      <button type="submit" disabled={busy} className={button.primary}>{busy ? "Saving…" : "Save"}</button>
    </form>
  );
}
