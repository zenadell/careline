"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { Icon } from "@/components/ui/Icon";
import { button } from "@/components/ui/button";
import { useToast } from "@/components/ui/useToast";
import { markPhoneChecked } from "@/lib/api/actions";
import { errorMessage } from "@/lib/api/errors";

/** Is this really her number? It is as soon as she signs in with the code sent to it, or when the nurse rings it while she is there. */
export function PhoneCheck({ patientId, phone, checked }: { patientId: string; phone: string; checked?: string }) {
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  const { toast, node } = useToast();

  return (
    <article className="cl-card p-5 flex flex-col gap-gutter-md">
      <h2 className="font-headline text-[17px] leading-6 text-on-surface border-b border-outline-variant pb-2">Her Phone</h2>
      {checked ? (
        <p className="flex items-center gap-2 text-body-md text-on-success-container">
          <Icon name="verified" size={20} /> Number confirmed on {checked}
        </p>
      ) : (
        <div className="flex flex-col gap-2 items-start">
          <p className="text-body-md text-on-surface">
            Not confirmed yet. It is as soon as she signs in to CareLine on her phone. Or ring{" "}
            <a href={`tel:${phone.replace(/\s/g, "")}`} className="font-mono text-mono-md text-primary hover:underline">
              {phone}
            </a>{" "}
            while she is with you. Did her phone ring?
          </p>
          <button
            type="button"
            disabled={busy}
            className={button.secondary}
            onClick={async () => {
              setBusy(true);
              try {
                await markPhoneChecked(patientId);
                toast("Number confirmed");
                router.refresh();
              } catch (e) {
                toast(errorMessage(e), "error");
              } finally {
                setBusy(false);
              }
            }}
          >
            Yes, it is her phone
          </button>
        </div>
      )}
      {node}
    </article>
  );
}
