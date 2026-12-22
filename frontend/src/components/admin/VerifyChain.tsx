"use client";

import { AnimatePresence, motion } from "motion/react";
import { useState } from "react";
import { Icon } from "@/components/ui/Icon";
import { button } from "@/components/ui/button";
import { verifyAuditChain } from "@/lib/api/actions";
import { errorMessage } from "@/lib/api/errors";

type Result = { ok: boolean; entries: number; broken_at_id: number | null };

/** Re-checks the audit log's hash chain on the server: any edited or deleted entry breaks it. */
export function VerifyChain() {
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<Result | null>(null);
  const [error, setError] = useState<string | null>(null);

  const check = async () => {
    setBusy(true);
    setError(null);
    try {
      setResult(await verifyAuditChain());
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="flex flex-col gap-4">
      <p className="text-body-sm text-white/80">
        Every entry carries a fingerprint of the one before it. If anyone edits or deletes a record, the chain breaks at that point.
      </p>
      <button type="button" onClick={check} disabled={busy} className={`${button.secondary} !bg-white !text-primary !border-transparent self-start`}>
        <Icon name={busy ? "progress_activity" : "verified_user"} size={18} className={busy ? "animate-spin" : ""} />
        {busy ? "Checking…" : result ? "Check again" : "Verify chain"}
      </button>
      <AnimatePresence mode="wait">
        {(result || error) && (
          <motion.div
            key={result ? `${result.ok}-${result.entries}` : "err"}
            initial={{ opacity: 0, y: 8, scale: 0.98 }}
            animate={{ opacity: 1, y: 0, scale: 1 }}
            exit={{ opacity: 0 }}
            role="status"
            className="flex items-start gap-2.5 rounded-2xl bg-white/12 border border-white/20 p-3"
          >
            <Icon name={error ? "error" : result!.ok ? "task_alt" : "gpp_bad"} size={22} />
            <span className="text-body-sm">
              {error
                ? error
                : result!.ok
                  ? `Intact — all ${result!.entries.toLocaleString("en-GB")} entries check out.`
                  : `Broken at entry #${result!.broken_at_id}. Investigate before trusting later records.`}
            </span>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}
