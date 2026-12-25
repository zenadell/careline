"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { Icon } from "@/components/ui/Icon";
import { button } from "@/components/ui/button";
import { useToast } from "@/components/ui/useToast";
import { callNow, getAiReady } from "@/lib/api/actions";
import { errorMessage } from "@/lib/api/errors";

/** Starts a CareLine check-in call to the patient right away (POST /patients/{id}/call-now). */
export function CallNowButton({ patientId }: { patientId: string }) {
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  const { toast, node } = useToast();
  useEffect(() => void getAiReady().catch(() => {}), []);

  return (
    <>
      <button
        type="button"
        disabled={busy}
        onClick={async () => {
          setBusy(true);
          try {
            const { call_id } = await callNow(patientId);
            if (call_id) router.push(`/calls?call=${call_id}`); // shows its live status
            else toast("The call was not placed. Check her consent for automated calls.", "error");
          } catch (e) {
            toast(errorMessage(e), "error");
          } finally {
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
