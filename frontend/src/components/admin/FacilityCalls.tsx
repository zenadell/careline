"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { Chip } from "@/components/ui/Chip";
import { field } from "@/components/ui/button";
import { useToast } from "@/components/ui/useToast";
import { setFacilityCalls } from "@/lib/api/actions";
import type { BLanguage } from "@/lib/api/backend";
import { errorMessage } from "@/lib/api/errors";
import { LANGUAGES } from "@/lib/api/map";

/** When a facility calls and in which languages. Saved at once; the facility can change it too, in its own settings. */
export function FacilityCalls({ id, name, time, languages }: { id: string; name: string; time: string; languages: BLanguage[] }) {
  const router = useRouter();
  const { toast, node } = useToast();
  const [at, setAt] = useState(time);
  const [spoken, setSpoken] = useState(languages);
  const [busy, setBusy] = useState(false);

  const save = async (change: { checkin_time?: string; languages?: BLanguage[] }, undo: () => void) => {
    setBusy(true);
    try {
      await setFacilityCalls(id, change);
      toast(`Saved for ${name}`);
      router.refresh();
    } catch (e) {
      undo();
      toast(errorMessage(e), "error");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
      <input
        type="time"
        aria-label={`Call time for ${name}`}
        min="07:00"
        max="20:00"
        value={at}
        disabled={busy}
        onChange={(e) => setAt(e.target.value)}
        onKeyDown={(e) => e.key === "Enter" && e.currentTarget.blur()}
        onBlur={(e) => {
          if (at === time) return;
          if (!at || !e.target.validity.valid) {
            setAt(time);
            return toast("Choose a time between 07:00 and 20:00", "error");
          }
          save({ checkin_time: at }, () => setAt(time));
        }}
        className={`${field} !w-auto !py-1 !text-body-sm`}
      />
      <div role="group" aria-label={`Languages for ${name}`} className="flex flex-wrap gap-1.5">
        {LANGUAGES.map((l) => (
          <Chip
            key={l.code}
            small
            label={l.label}
            checked={spoken.includes(l.code)}
            disabled={busy}
            onChange={(e) => {
              const next = LANGUAGES.map((x) => x.code).filter((c) => (c === l.code ? e.target.checked : spoken.includes(c)));
              if (!next.length) return toast("A facility needs at least one language", "error");
              setSpoken(next);
              save({ languages: next }, () => setSpoken(spoken));
            }}
          />
        ))}
      </div>
      {node}
    </div>
  );
}
