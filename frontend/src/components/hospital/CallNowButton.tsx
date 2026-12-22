"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { Icon } from "@/components/ui/Icon";
import { button } from "@/components/ui/button";
import { useToast } from "@/components/ui/useToast";
import { callNow } from "@/lib/api/actions";
import { errorMessage } from "@/lib/api/errors";

/** Starts a CareLine check-in call to the patient right away (POST /patients/{id}/call-now). */
export function CallNowButton({ patientId, name }: { patientId: string; name: string }) {
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  const { toast, node } = useToast();

  return (
    <>
      <button
        type="button"
        disabled={busy}
        onClick={async () => {
          setBusy(true);
          try {
            await callNow(patientId);
            toast(`Calling ${name} now`);
            router.refresh();
          } catch (e) {
            toast(errorMessage(e), "error");
          } finally {
            setBusy(false);
          }
        }}
        className={button.primary}
      >
        <Icon name="phone_forwarded" size={18} />
        {busy ? "Starting call…" : "Call now"}
      </button>
      {node}
    </>
  );
}
