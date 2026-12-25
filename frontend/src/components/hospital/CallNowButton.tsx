"use client";

import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { Icon } from "@/components/ui/Icon";
import { button } from "@/components/ui/button";
import { useToast } from "@/components/ui/useToast";
import { callNow, getAiReady } from "@/lib/api/actions";
import { ApiError } from "@/lib/api/errors";

/** Starts a CareLine check-in call to the patient right away (POST /patients/{id}/call-now). The backend makes one call of many clicks. */
export function CallNowButton({ patientId }: { patientId: string }) {
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  const asked = useRef(false); // a second click can come before the button is drawn as switched off
  const { toast, node } = useToast();
  useEffect(() => void getAiReady().catch(() => {}), []);

  return (
    <>
      <button
        type="button"
        disabled={busy}
        onClick={async () => {
          if (asked.current) return;
          asked.current = true;
          setBusy(true);
          try {
            const { call_id } = await callNow(patientId);
            router.push(`/calls?call=${call_id}`); // shows its live status, also of a call that was there already
            await new Promise((r) => setTimeout(r, 4000)); // stays off while that page opens
          } catch (e) {
            toast(e instanceof ApiError ? e.message : "CareLine did not answer. Look at the Calls page before you try again.", "error");
          } finally {
            asked.current = false;
            setBusy(false);
          }
        }}
        className={button.secondary}
      >
        <Icon name="phone_forwarded" size={18} />
        {busy ? "Starting call…" : "Let the AI call"}
      </button>
      {node}
    </>
  );
}
