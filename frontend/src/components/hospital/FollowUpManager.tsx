"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { Icon } from "@/components/ui/Icon";
import { PageHeader } from "@/components/ui/PageHeader";
import { Pill } from "@/components/ui/Pill";
import { button, field } from "@/components/ui/button";
import { useToast } from "@/components/ui/useToast";
import { cancelFollowUp, scheduleFollowUp } from "@/lib/api/actions";
import { errorMessage } from "@/lib/api/errors";
import { todayLagos } from "@/lib/api/map";
import type { FollowUpTab } from "@/lib/api";
import type { FollowUp } from "@/lib/types";

const TABS: { key: FollowUpTab; label: string }[] = [
  { key: "all", label: "All" },
  { key: "scheduled", label: "Scheduled" },
  { key: "completed", label: "Completed" },
  { key: "missed", label: "Missed" },
  { key: "failed", label: "Failed" },
  { key: "awaiting", label: "Cancelled" },
];

export function FollowUpManager({
  items: initial,
  counts,
  tab,
  pager,
  purposes,
  patients,
  staff,
  canSchedule,
}: {
  items: FollowUp[];
  counts: Record<FollowUpTab, number>;
  tab: FollowUpTab;
  pager?: React.ReactNode;
  purposes: string[];
  patients: { id: string; name: string; ref: string }[];
  staff: { id: string; name: string }[];
  canSchedule: boolean;
}) {
  const router = useRouter();
  const TODAY = todayLagos();
  const [items, setItems] = useState(initial);
  const [cancelling, setCancelling] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const { toast, node } = useToast();
  const rows = tab === "all" ? items : items.filter((i) => i.queue === tab);

  return (
    <>
      <PageHeader title="Follow-up Management" description="Schedule automated CareLine voice calls and monitor follow-up queues" />

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
        <div className="lg:col-span-8 flex flex-col gap-gutter-md">
          <div role="tablist" aria-label="Follow-up queues" className="flex flex-wrap items-center gap-2 border-b border-outline-variant pb-3">
            {TABS.map((t) => {
              const selected = t.key === tab;
              return (
                <Link
                  key={t.key}
                  role="tab"
                  href={t.key === "all" ? "/follow-ups" : `/follow-ups?tab=${t.key}`}
                  scroll={false}
                  id={`tab-${t.key}`}
                  aria-selected={selected}
                  aria-controls="followup-panel"
                  className={`px-3.5 py-2 rounded-full text-label-md font-label transition-colors duration-state-change ${selected ? "bg-primary text-on-primary" : "bg-surface-card border border-outline-variant text-on-surface hover:bg-soft-blush"}`}
                >
                  {t.label} ({counts[t.key].toLocaleString("en-GB")})
                </Link>
              );
            })}
          </div>

          <div id="followup-panel" role="tabpanel" aria-labelledby={`tab-${tab}`} className="cl-card overflow-hidden">
            <div className="overflow-x-auto">
              <table className="w-full text-left border-collapse">
                <thead className="bg-surface-subtle border-b border-outline-variant">
                  <tr>
                    {["Date & Time (WAT)", "Patient", "Call Purpose", "Assigned To", "Attempts", "Status", ""].map((h) => (
                      <th key={h} scope="col" className="px-gutter-md py-3 font-label text-label-md text-on-surface">
                        {h}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody className="divide-y divide-outline-variant">
                  {rows.map((r) => (
                    <tr key={r.id} className="hover:bg-soft-blush/30">
                      <td className="px-gutter-md py-3 font-mono text-mono-sm text-on-surface whitespace-nowrap">{r.when}</td>
                      <td className="px-gutter-md py-3">
                        <div className="font-label text-label-lg text-primary">{r.patientName}</div>
                        <div className="font-mono text-mono-sm text-text-secondary">{r.patientRef}</div>
                      </td>
                      <td className="px-gutter-md py-3">
                        <Pill tone={r.purpose.tone} dot={false}>{r.purpose.label}</Pill>
                      </td>
                      <td className="px-gutter-md py-3 text-body-md text-on-surface">{r.worker}</td>
                      <td className="px-gutter-md py-3 text-body-md text-on-surface whitespace-nowrap">{r.attempts}</td>
                      <td className="px-gutter-md py-3">
                        <Pill tone={r.status.tone}>{r.status.label}</Pill>
                      </td>
                      <td className="px-gutter-md py-3 text-right">
                        {canSchedule && r.cancellable && (
                          <button
                            type="button"
                            disabled={cancelling === r.id}
                            onClick={async () => {
                              setCancelling(r.id);
                              try {
                                await cancelFollowUp(r.id);
                                setItems((prev) => prev.map((i) => (i.id === r.id ? { ...i, queue: "awaiting", cancellable: false, status: { label: "Cancelled", tone: "neutral" } } : i)));
                                toast(`Call to ${r.patientName} cancelled`);
                                router.refresh();
                              } catch (err) {
                                toast(errorMessage(err), "error");
                              } finally {
                                setCancelling(null);
                              }
                            }}
                            className={button.small}
                          >
                            {cancelling === r.id ? "Cancelling…" : "Cancel"}
                          </button>
                        )}
                      </td>
                    </tr>
                  ))}
                  {rows.length === 0 && (
                    <tr>
                      <td colSpan={7} className="px-gutter-md py-section text-center text-body-md text-text-secondary">
                        Nothing in this queue.
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
            {pager}
          </div>
        </div>

        {canSchedule && (
        <aside className="lg:col-span-4 cl-card p-5 flex flex-col gap-gutter-md" aria-label="Schedule follow-up">
          <header>
            <h2 className="font-headline text-[17px] leading-6 text-on-surface">Schedule Follow-up Call</h2>
            <p className="text-body-sm text-text-secondary">Configure an automated CareLine voice check-in</p>
          </header>
          <form
            className="flex flex-col gap-gutter-md"
            onSubmit={async (e) => {
              e.preventDefault();
              const f = new FormData(e.currentTarget);
              const patientId = String(f.get("patient"));
              const patient = patients.find((p) => p.id === patientId);
              setBusy(true);
              try {
                const created = await scheduleFollowUp({ patientId, reason: String(f.get("purpose")), date: String(f.get("date")), time: String(f.get("time")), assignedTo: String(f.get("assigned")) });
                setItems((prev) => [{ ...created, worker: staff.find((s) => s.id === String(f.get("assigned")))?.name ?? created.worker }, ...prev]);
                toast(`Voice call scheduled for ${patient?.name ?? "the patient"}`);
                router.refresh();
              } catch (err) {
                toast(errorMessage(err), "error");
              } finally {
                setBusy(false);
              }
            }}
          >
            <label className="flex flex-col gap-1">
              <span className="font-label text-label-md text-on-surface">Patient</span>
              <select name="patient" required className={field}>
                {patients.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.name} ({p.ref})
                  </option>
                ))}
              </select>
            </label>
            <label className="flex flex-col gap-1">
              <span className="font-label text-label-md text-on-surface">Call Purpose</span>
              <select name="purpose" className={field}>
                {purposes.map((p) => (
                  <option key={p}>{p}</option>
                ))}
              </select>
            </label>
            <label className="flex flex-col gap-1">
              <span className="font-label text-label-md text-on-surface">Assigned worker</span>
              <select name="assigned" className={field}>
                <option value="">Her usual worker, if she has one</option>
                {staff.map((s) => (
                  <option key={s.id} value={s.id}>
                    {s.name}
                  </option>
                ))}
              </select>
            </label>
            <div className="grid grid-cols-2 gap-gutter-sm">
              <label className="flex flex-col gap-1">
                <span className="font-label text-label-md text-on-surface">Date</span>
                <input name="date" type="date" required defaultValue={TODAY} min={TODAY} className={field} />
              </label>
              <label className="flex flex-col gap-1">
                <span className="font-label text-label-md text-on-surface">Time (WAT)</span>
                <input name="time" type="time" required defaultValue="09:30" className={field} />
              </label>
            </div>
            <p className="text-body-sm text-text-secondary">The patient must have agreed to automated calls. CareLine retries automatically if she does not answer.</p>
            <button type="submit" disabled={busy} className={`${button.primary} w-full py-2.5`}>
              <Icon name="phone_forwarded" size={18} />
              {busy ? "Scheduling…" : "Schedule Voice Call"}
            </button>
          </form>
        </aside>
        )}
      </div>
      {node}
    </>
  );
}
