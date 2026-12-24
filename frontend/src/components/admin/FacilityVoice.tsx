"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { VoiceSample } from "@/components/ui/VoiceSample";
import { field } from "@/components/ui/button";
import { useToast } from "@/components/ui/useToast";
import { setFacilityCalls } from "@/lib/api/actions";
import type { BVoice } from "@/lib/api/backend";
import { errorMessage } from "@/lib/api/errors";
import { VOICES, voiceLabel } from "@/lib/api/map";

/** The voice this facility's mothers hear. Saved as soon as it is chosen, and used from the next call. */
export function FacilityVoice({ id, name, voice }: { id: string; name: string; voice: BVoice }) {
  const router = useRouter();
  const { toast, node } = useToast();
  const [chosen, setChosen] = useState(voice);
  const [busy, setBusy] = useState(false);

  return (
    <div className="flex items-center gap-1.5">
      <select
        aria-label={`Voice for ${name}`}
        value={chosen}
        disabled={busy}
        onChange={async (e) => {
          const next = e.target.value as BVoice;
          setChosen(next);
          setBusy(true);
          try {
            await setFacilityCalls(id, { voice: next });
            toast(`${name} now calls with ${voiceLabel(next)}`);
            router.refresh();
          } catch (err) {
            setChosen(chosen);
            toast(errorMessage(err), "error");
          } finally {
            setBusy(false);
          }
        }}
        className={`${field} !w-auto !py-1 !pr-9 !text-body-sm`}
      >
        {VOICES.map((v) => (
          <option key={v.id} value={v.id}>
            {v.label}
          </option>
        ))}
      </select>
      <VoiceSample voice={chosen} iconOnly />
      {node}
    </div>
  );
}
