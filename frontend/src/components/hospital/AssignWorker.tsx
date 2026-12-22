"use client";

import { AnimatePresence, motion } from "motion/react";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { Icon } from "@/components/ui/Icon";
import { button, field } from "@/components/ui/button";
import { useToast } from "@/components/ui/useToast";
import { assignPatientWorker } from "@/lib/api/actions";
import { errorMessage } from "@/lib/api/errors";

/** Shows the patient's usual worker and lets staff with patients:write change it. */
export function AssignWorker({
  patientId,
  patientName,
  current,
  staff,
}: {
  patientId: string;
  patientName: string;
  current: string | null;
  staff: { id: string; name: string }[];
}) {
  const router = useRouter();
  const { toast, node } = useToast();
  const [editing, setEditing] = useState(false);
  const [value, setValue] = useState(current ?? "");
  const [busy, setBusy] = useState(false);
  // Someone who has since left the team can still be the current worker.
  const name = staff.find((s) => s.id === current)?.name ?? (current ? "A former team member" : "Not assigned");

  const save = async () => {
    setBusy(true);
    try {
      await assignPatientWorker(patientId, value || null);
      const who = staff.find((s) => s.id === value)?.name;
      toast(who ? `${patientName} is now with ${who}` : `${patientName} has no assigned worker`);
      setEditing(false);
      router.refresh();
    } catch (e) {
      toast(errorMessage(e), "error");
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      <AnimatePresence mode="wait" initial={false}>
        {editing ? (
          <motion.div key="edit" initial={{ opacity: 0, y: -4 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }} className="flex flex-col gap-2 mt-1">
            <select aria-label="Assigned worker" value={value} onChange={(e) => setValue(e.target.value)} className={field} autoFocus>
              <option value="">Not assigned</option>
              {staff.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.name}
                </option>
              ))}
            </select>
            <div className="flex gap-2">
              <button type="button" onClick={save} disabled={busy || value === (current ?? "")} className={button.smallPrimary}>
                {busy ? "Saving…" : "Save"}
              </button>
              <button
                type="button"
                onClick={() => {
                  setValue(current ?? "");
                  setEditing(false);
                }}
                className={button.small}
              >
                Cancel
              </button>
            </div>
            <span className="text-body-sm text-text-secondary">New calls go to this person. Calls already scheduled keep their worker.</span>
          </motion.div>
        ) : (
          <motion.span key="view" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} className="flex items-center justify-between gap-2">
            <span className={current ? "" : "text-text-secondary"}>{name}</span>
            <button type="button" onClick={() => setEditing(true)} className={button.small} aria-label={`Change assigned worker for ${patientName}`}>
              <Icon name="edit" size={16} />
              Change
            </button>
          </motion.span>
        )}
      </AnimatePresence>
      {node}
    </>
  );
}
