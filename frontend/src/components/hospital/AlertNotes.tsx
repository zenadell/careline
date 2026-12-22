"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { button, field } from "@/components/ui/button";
import { useToast } from "@/components/ui/useToast";
import { acknowledgeAlert, addAlertNote, resolveAlert } from "@/lib/api/actions";
import { errorMessage } from "@/lib/api/errors";
import { RESOLUTION_ACTIONS, resolutionLabel } from "@/lib/api/map";
import type { Alert } from "@/lib/types";

/** Acknowledge and resolve a clinical alert (POST /alerts/{id}/acknowledge and /resolve). */
export function AlertNotes({ alert, canAct }: { alert: Alert; canAct: boolean }) {
  const router = useRouter();
  const [action, setAction] = useState(RESOLUTION_ACTIONS[0].code);
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState<"ack" | "note" | "resolve" | null>(null);
  const { toast, node } = useToast();
  const resolved = alert.state === "resolved";

  const run = async (kind: "ack" | "note" | "resolve", fn: () => Promise<unknown>, done: string) => {
    setBusy(kind);
    try {
      await fn();
      toast(done);
      router.refresh();
    } catch (e) {
      toast(errorMessage(e), "error");
    } finally {
      setBusy(null);
    }
  };

  return (
    <article className="cl-card p-5 flex flex-col gap-gutter-md">
      <h2 className="font-headline text-headline-sm text-on-surface">Response &amp; Resolution</h2>

      {alert.notes.length > 0 && (
        <ul className="flex flex-col gap-2" aria-label="Notes">
          {alert.notes.map((n) => (
            <li key={n} className="p-3 rounded-xl bg-surface-subtle border border-outline-variant">
              <p className="text-body-md text-on-surface whitespace-pre-wrap">{n}</p>
            </li>
          ))}
        </ul>
      )}

      {resolved ? (
        <p className="text-body-md text-on-success-container font-semibold">This alert is resolved. {alert.status.label.replace(/^Resolved • /, "Action: ")}</p>
      ) : !canAct ? (
        <p className="text-body-sm text-text-secondary">Your role can view alerts but not act on them.</p>
      ) : (
        <>
          {alert.state === "open" && (
            <button type="button" disabled={!!busy} onClick={() => run("ack", () => acknowledgeAlert(alert.id), "Alert acknowledged — it is now assigned to you")} className={`${button.secondary} w-full py-2.5`}>
              {busy === "ack" ? "Acknowledging…" : "Acknowledge — I'm handling this"}
            </button>
          )}
          <form
            className="flex flex-col gap-gutter-md"
            onSubmit={(e) => {
              e.preventDefault();
              if (note.trim().length < 5) return;
              run("resolve", () => resolveAlert(alert.id, action, note.trim()), `Alert resolved: ${resolutionLabel(action)}`);
            }}
          >
            <label className="flex flex-col gap-1">
              <span className="font-label text-label-md text-on-surface">What did you do?</span>
              <select value={action} onChange={(e) => setAction(e.target.value)} className={field}>
                {RESOLUTION_ACTIONS.map((r) => (
                  <option key={r.code} value={r.code}>
                    {r.label}
                  </option>
                ))}
              </select>
            </label>
            <label className="flex flex-col gap-1">
              <span className="font-label text-label-md text-on-surface">Clinical note (at least 5 characters)</span>
              <textarea
                rows={4}
                value={note}
                minLength={5}
                maxLength={2000}
                required
                onChange={(e) => setNote(e.target.value)}
                placeholder="Phone call outcome, blood pressure reading, referral instructions..."
                className={field}
              />
            </label>
            <button
              type="button"
              disabled={!!busy || note.trim().length < 5}
              onClick={() =>
                run(
                  "note",
                  async () => {
                    await addAlertNote(alert.id, note.trim());
                    setNote("");
                  },
                  "Note saved. The alert is still open.",
                )
              }
              className={`${button.secondary} w-full py-2.5`}
            >
              {busy === "note" ? "Saving…" : "Save Note, Keep Open"}
            </button>
            <button type="submit" disabled={!!busy || note.trim().length < 5} className={`${button.primary} w-full py-2.5`}>
              {busy === "resolve" ? "Resolving…" : "Resolve Alert"}
            </button>
          </form>
        </>
      )}
      {node}
    </article>
  );
}
