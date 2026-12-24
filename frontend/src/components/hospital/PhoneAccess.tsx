"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { Dialog } from "@/components/ui/Dialog";
import { Icon } from "@/components/ui/Icon";
import { button } from "@/components/ui/button";
import { useToast } from "@/components/ui/useToast";
import { giveSignInCode, markPhoneChecked } from "@/lib/api/actions";
import { errorMessage } from "@/lib/api/errors";

/**
 * Is this really her number? The nurse rings it while she is at the desk. And the codes with which she, and the person
 * CareLine rings for her, sign in on their own phones: by SMS where CareLine can send it, otherwise from the nurse.
 */
export function PhoneAccess({ patientId, phone, checked, bySms, contact }: { patientId: string; phone: string; checked?: string; bySms?: boolean; contact?: string }) {
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  const [given, setGiven] = useState<{ name: string; phone: string; code: string; page: string } | null>(null);
  const { toast, node } = useToast();
  const run = async (fn: () => Promise<void>) => {
    setBusy(true);
    try {
      await fn();
    } catch (e) {
      toast(errorMessage(e), "error");
    } finally {
      setBusy(false);
    }
  };
  const give = (who: "patient" | "contact") => run(async () => setGiven(await giveSignInCode(patientId, who)));

  return (
    <article className="cl-card p-5 flex flex-col gap-gutter-md">
      <h2 className="font-headline text-[17px] leading-6 text-on-surface border-b border-outline-variant pb-2">Her Phone</h2>
      {checked ? (
        <p className="flex items-center gap-2 text-body-md text-on-success-container">
          <Icon name="verified" size={20} /> Number checked on {checked}
        </p>
      ) : (
        <div className="flex flex-col gap-2 items-start">
          <p className="text-body-md text-on-surface">
            Not checked yet. While she is with you, ring{" "}
            <a href={`tel:${phone.replace(/\s/g, "")}`} className="font-mono text-mono-md text-primary hover:underline">
              {phone}
            </a>
            . Did her phone ring?
          </p>
          <button
            type="button"
            disabled={busy}
            className={button.secondary}
            onClick={() =>
              run(async () => {
                await markPhoneChecked(patientId);
                toast("Number checked");
                router.refresh();
              })
            }
          >
            Yes, it is her phone
          </button>
        </div>
      )}
      <div className="flex flex-col gap-2 pt-3 border-t border-outline-variant">
        <p className="text-body-sm text-text-secondary">
          {bySms
            ? "Their sign-in code comes to their own phone by SMS. Only if no SMS arrives, give a code here:"
            : "A code to sign in to CareLine on their own phone. Write it on her card: it keeps working until you give a new one."}
        </p>
        <div className="flex flex-wrap gap-2">
          <button type="button" disabled={busy} onClick={() => give("patient")} className={button.small}>
            Code for her
          </button>
          {contact && (
            <button type="button" disabled={busy} onClick={() => give("contact")} className={button.small}>
              Code for {contact}
            </button>
          )}
        </div>
      </div>
      <Dialog open={!!given} title="Sign-in code" onClose={() => setGiven(null)}>
        {given && (
          <div className="flex flex-col gap-gutter-md">
            <div className="p-gutter-md rounded-xl bg-surface-subtle border border-outline-variant flex flex-col items-center gap-1">
              <span className="font-label text-label-sm text-text-secondary">For {given.name} (shown only once)</span>
              <code className="font-mono text-[32px] leading-10 tracking-[0.25em] text-on-surface select-all">{given.code}</code>
            </div>
            <p className="text-body-md text-on-surface">
              They open <strong>{typeof window === "undefined" ? "" : window.location.host}{given.page}</strong>, type {given.phone}, then this code. An older code stops working.
            </p>
            <div className="flex justify-end">
              <button type="button" onClick={() => setGiven(null)} className={button.primary}>
                Done
              </button>
            </div>
          </div>
        )}
      </Dialog>
      {node}
    </article>
  );
}
