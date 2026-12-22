"use client";

import Link from "next/link";
import { useState } from "react";
import { Icon } from "@/components/ui/Icon";
import { Dialog } from "@/components/ui/Dialog";
import { PageHeader } from "@/components/ui/PageHeader";
import { Pill } from "@/components/ui/Pill";
import { button, field } from "@/components/ui/button";
import { useToast } from "@/components/ui/useToast";
import { markAppointment, rescheduleAppointment } from "@/lib/api/actions";
import { errorMessage } from "@/lib/api/errors";
import { todayLagos } from "@/lib/api/map";
import type { Appointment } from "@/lib/types";

const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
const SHORT = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const GROUPS: { key: Appointment["group"]; label: string }[] = [
  { key: "upcoming", label: "Upcoming" },
  { key: "missed", label: "Missed" },
  { key: "completed", label: "Completed" },
];

function whenLabel(date: string, time: string) {
  const [, m, d] = date.split("-").map(Number);
  return `${date === todayLagos() ? "Today" : `${d} ${SHORT[m - 1]}`}${time ? `, ${time} WAT` : ""}`;
}

export function AppointmentsView({ items: initial, canEdit }: { items: Appointment[]; canEdit: boolean }) {
  const TODAY = todayLagos();
  const [items, setItems] = useState(initial);
  const [group, setGroup] = useState<Appointment["group"]>("upcoming");
  const [view, setView] = useState<"list" | "calendar">("list");
  const [month, setMonth] = useState(() => ({ y: Number(TODAY.slice(0, 4)), m: Number(TODAY.slice(5, 7)) - 1 })); // 0-based month
  const [editing, setEditing] = useState<Appointment | null>(null);
  const [busy, setBusy] = useState(false);
  const { toast, node } = useToast();

  const rows = items.filter((a) => a.group === group);
  const replace = (next: Appointment) => setItems((prev) => prev.map((a) => (a.id === next.id ? next : a)));
  const mark = async (a: Appointment, status: "attended" | "missed") => {
    setBusy(true);
    try {
      replace(await markAppointment(a.id, status));
      toast(`${a.patientName}'s visit marked as ${status}`);
    } catch (err) {
      toast(errorMessage(err), "error");
    } finally {
      setBusy(false);
    }
  };

  // Monday-first month grid
  const first = new Date(month.y, month.m, 1);
  const offset = (first.getDay() + 6) % 7;
  const daysInMonth = new Date(month.y, month.m + 1, 0).getDate();
  const cells: { day: number; iso: string; outside: boolean }[] = [];
  for (let i = 0; i < offset + daysInMonth; i += 7) {
    for (let j = 0; j < 7; j++) {
      const d = new Date(month.y, month.m, 1 - offset + i + j);
      const iso = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
      cells.push({ day: d.getDate(), iso, outside: d.getMonth() !== month.m });
    }
  }
  const byDate = (iso: string) => items.filter((a) => a.date === iso);
  const shift = (n: number) => setMonth(({ y, m }) => ({ y: y + Math.floor((m + n) / 12), m: (m + n + 12) % 12 }));

  return (
    <>
      <PageHeader
        title="Appointments & Reminders"
        description="Coordinate antenatal clinic visits, voice reminders, and missed-visit rescheduling"
        actions={
          <div className="inline-flex rounded-full border border-outline-variant bg-surface-card p-1" role="group" aria-label="View">
            {(["list", "calendar"] as const).map((v) => (
              <button key={v} type="button" aria-pressed={view === v} onClick={() => setView(v)} className={`px-3 py-1.5 rounded-full text-label-md font-label ${view === v ? "bg-primary text-on-primary" : "text-on-surface hover:bg-soft-blush"}`}>
                {v === "list" ? "List View" : "Calendar View"}
              </button>
            ))}
          </div>
        }
      />

      {view === "list" && (
        <div role="tablist" aria-label="Appointment groups" className="flex flex-wrap items-center gap-2">
          {GROUPS.map((g) => (
            <button
              key={g.key}
              role="tab"
              type="button"
              aria-selected={group === g.key}
              onClick={() => setGroup(g.key)}
              className={`px-3.5 py-2 rounded-full text-label-md font-label ${group === g.key ? "bg-primary text-on-primary" : "bg-surface-card border border-outline-variant text-on-surface hover:bg-soft-blush"}`}
            >
              {g.label} ({items.filter((a) => a.group === g.key).length})
            </button>
          ))}
        </div>
      )}

      <section className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
        <article className={`${view === "calendar" ? "lg:col-span-12" : "lg:col-span-4"} cl-card p-5 flex flex-col gap-gutter-md`}>
          <header className="flex items-center justify-between">
            <h2 className="font-headline text-[17px] leading-6 text-on-surface">
              {MONTHS[month.m]} {month.y}
            </h2>
            <div className="flex items-center gap-1">
              <button type="button" aria-label="Previous month" onClick={() => shift(-1)} className="w-8 h-8 rounded-full border border-outline-variant flex items-center justify-center hover:bg-soft-blush">
                <Icon name="chevron_left" size={18} />
              </button>
              <button type="button" aria-label="Next month" onClick={() => shift(1)} className="w-8 h-8 rounded-full border border-outline-variant flex items-center justify-center hover:bg-soft-blush">
                <Icon name="chevron_right" size={18} />
              </button>
            </div>
          </header>
          <div className="grid grid-cols-7 gap-1 text-center text-label-sm font-label text-text-secondary" aria-hidden="true">
            {["M", "T", "W", "T", "F", "S", "S"].map((d, i) => (
              <span key={i}>{d}</span>
            ))}
          </div>
          <div className="grid grid-cols-7 gap-1 text-center text-body-sm">
            {cells.map((c) => {
              const appts = byDate(c.iso);
              const isToday = c.iso === TODAY;
              const cls = c.outside ? "text-text-secondary" : isToday ? "bg-primary text-on-primary font-semibold" : appts.length ? "bg-soft-blush text-primary font-semibold" : "";
              return (
                <div key={c.iso} className={`rounded flex flex-col items-center ${view === "calendar" ? "min-h-20 p-1 border border-outline-variant/60" : "py-2"} ${view === "calendar" && !c.outside && isToday ? "border-primary" : ""}`}>
                  <span className={`${view === "calendar" ? "w-7 h-7 flex items-center justify-center rounded" : "w-full py-0 rounded"} ${cls}`} title={appts.length ? `${appts.length} appointment${appts.length > 1 ? "s" : ""}` : undefined}>
                    {c.day}
                    {appts.length > 0 && <span className="sr-only"> — {appts.length} appointment{appts.length > 1 ? "s" : ""}</span>}
                  </span>
                  {view === "calendar" &&
                    appts.map((a) => (
                      <span key={a.id} className="mt-1 w-full truncate rounded bg-soft-blush px-1 text-[11px] leading-4 text-on-soft-blush">
                        {a.time} {a.patientName.split(" ")[0]}
                      </span>
                    ))}
                </div>
              );
            })}
          </div>
        </article>

        {view === "list" && (
          <article className="lg:col-span-8 cl-card overflow-hidden">
            <div className="overflow-x-auto">
              <table className="w-full text-left border-collapse">
                <thead className="bg-surface-subtle border-b border-outline-variant">
                  <tr>
                    {["Patient", "Date & Time", "Visit Type", "Voice Reminder"].map((h) => (
                      <th key={h} scope="col" className="px-gutter-md py-3 font-label text-label-md text-on-surface">
                        {h}
                      </th>
                    ))}
                    <th scope="col" className="px-gutter-md py-3 text-right font-label text-label-md text-on-surface">
                      Actions
                    </th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-outline-variant">
                  {rows.map((a) => (
                    <tr key={a.id} className="hover:bg-surface">
                      <td className="px-gutter-md py-3.5">
                        <Link href={`/patients/${a.patientId}`} className="font-label text-label-lg text-primary hover:underline">
                          {a.patientName}
                        </Link>
                        <div className="font-mono text-mono-sm text-text-secondary">{a.patientRef}</div>
                      </td>
                      <td className="px-gutter-md py-3.5 font-mono text-mono-sm text-on-surface whitespace-nowrap">{whenLabel(a.date, a.time)}</td>
                      <td className="px-gutter-md py-3.5 text-body-md text-on-surface">{a.visitType}</td>
                      <td className="px-gutter-md py-3.5">
                        <Pill tone={a.reminder.tone}>{a.reminder.label}</Pill>
                      </td>
                      <td className="px-gutter-md py-3.5 text-right">
                        {canEdit && group !== "completed" && (
                          <div className="flex justify-end gap-2">
                            {a.date <= TODAY && (
                              <button type="button" disabled={busy} onClick={() => mark(a, "attended")} className={button.smallPrimary}>
                                Attended
                              </button>
                            )}
                            {a.date <= TODAY && group === "upcoming" && (
                              <button type="button" disabled={busy} onClick={() => mark(a, "missed")} className={button.small}>
                                Missed
                              </button>
                            )}
                            <button type="button" onClick={() => setEditing(a)} className={button.small}>
                              Reschedule
                            </button>
                          </div>
                        )}
                      </td>
                    </tr>
                  ))}
                  {rows.length === 0 && (
                    <tr>
                      <td colSpan={5} className="px-gutter-md py-section text-center text-body-md text-text-secondary">
                        No appointments in this group.
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          </article>
        )}
      </section>

      <Dialog open={!!editing} title="Reschedule appointment" onClose={() => setEditing(null)}>
        {editing && (
          <form
            className="flex flex-col gap-gutter-md"
            onSubmit={async (e) => {
              e.preventDefault();
              const f = new FormData(e.currentTarget);
              const date = String(f.get("date"));
              const time = String(f.get("time"));
              setBusy(true);
              try {
                replace(await rescheduleAppointment(editing.id, date, time));
              } catch (err) {
                setBusy(false);
                toast(errorMessage(err), "error");
                return;
              }
              setBusy(false);
              toast(`${editing.patientName}'s appointment moved to ${whenLabel(date, time)}`);
              setEditing(null);
            }}
          >
            <p className="text-body-md text-text-secondary">
              {editing.patientName} • {editing.visitType}. The CareLine reminder call moves with it.
            </p>
            <div className="grid grid-cols-2 gap-gutter-sm">
              <label className="flex flex-col gap-1">
                <span className="font-label text-label-md text-on-surface">New date</span>
                <input name="date" type="date" required defaultValue={editing.date < TODAY ? TODAY : editing.date} min={TODAY} className={field} />
              </label>
              <label className="flex flex-col gap-1">
                <span className="font-label text-label-md text-on-surface">New time (WAT)</span>
                <input name="time" type="time" required defaultValue={editing.time} className={field} />
              </label>
            </div>
            <div className="flex justify-end gap-gutter-sm">
              <button type="button" onClick={() => setEditing(null)} className={button.secondary}>
                Cancel
              </button>
              <button type="submit" disabled={busy} className={button.primary}>
                {busy ? "Saving…" : "Save new time"}
              </button>
            </div>
          </form>
        )}
      </Dialog>
      {node}
    </>
  );
}
