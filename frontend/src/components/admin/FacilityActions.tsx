"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { Icon } from "@/components/ui/Icon";
import { button } from "@/components/ui/button";
import { useToast } from "@/components/ui/useToast";
import { facilityAction, type FacilityAction } from "@/lib/api/actions";
import { errorMessage } from "@/lib/api/errors";
import type { FacilityStatus } from "@/lib/api/admin";

/** The moves the backend allows from each status. */
const MOVES: Record<FacilityStatus, { action: FacilityAction; label: string; icon: string; primary?: boolean; confirm?: string }[]> = {
  pending: [
    { action: "approve", label: "Approve", icon: "check", primary: true },
    { action: "reject", label: "Reject", icon: "close", confirm: "Reject this facility? Its admin will not be able to sign in." },
  ],
  approved: [{ action: "suspend", label: "Suspend", icon: "pause", confirm: "Suspend this facility? All its staff will be signed out of CareLine until you reinstate it." }],
  suspended: [{ action: "reinstate", label: "Reinstate", icon: "play_arrow", primary: true }],
  rejected: [],
};

const DONE: Record<FacilityAction, string> = { approve: "approved", reject: "rejected", suspend: "suspended", reinstate: "reinstated" };

export function FacilityActions({ id, name, status }: { id: string; name: string; status: FacilityStatus }) {
  const router = useRouter();
  const { toast, node } = useToast();
  const [busy, setBusy] = useState<FacilityAction | null>(null);
  const moves = MOVES[status];
  if (!moves.length) return <span className="text-body-sm text-text-secondary">—</span>;

  const run = async (m: (typeof moves)[number]) => {
    if (m.confirm && !window.confirm(`${name}\n\n${m.confirm}`)) return;
    setBusy(m.action);
    try {
      await facilityAction(id, m.action);
      toast(`${name} ${DONE[m.action]}`);
      router.refresh();
    } catch (e) {
      toast(errorMessage(e), "error");
    } finally {
      setBusy(null);
    }
  };

  return (
    <div className="flex items-center gap-1.5">
      {moves.map((m) => (
        <button key={m.action} type="button" disabled={busy !== null} onClick={() => run(m)} className={m.primary ? button.smallPrimary : button.small}>
          <Icon name={busy === m.action ? "progress_activity" : m.icon} size={16} className={busy === m.action ? "animate-spin" : ""} />
          {m.label}
        </button>
      ))}
      {node}
    </div>
  );
}
