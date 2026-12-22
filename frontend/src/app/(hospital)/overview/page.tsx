import Link from "next/link";
import { Icon } from "@/components/ui/Icon";
import { Pill } from "@/components/ui/Pill";
import { button } from "@/components/ui/button";
import { getDashboard, listAlerts, listAppointments } from "@/lib/api";
import { todayLagos } from "@/lib/api/map";

/** Shows a signed-in person's own data, so it waits for the backend (no static shell). */
export const instant = false;

export const metadata = { title: "Overview — CareLine" };

const card = "bg-surface-card border border-outline-variant rounded-md";

export default async function OverviewPage() {
  const [stats, alerts, appts] = await Promise.all([getDashboard(), listAlerts(), listAppointments()]);
  const k = stats.kpis;
  const maxCompleted = Math.max(1, ...stats.activity.map((a) => a.completed));
  const TODAY = todayLagos();
  const upcoming = appts.items.filter((a) => a.group === "upcoming").slice(0, 3);

  const kpis = [
    { label: "Total Registered", value: k.totalRegistered, icon: "group", iconClass: "text-primary", sub: "All patients at this facility", subClass: "text-text-secondary" },
    { label: "Actively Monitored", value: k.actively.total, icon: "monitoring", iconClass: "text-primary", sub: `${k.actively.anc} ANC • ${k.actively.pnc} PNC`, subClass: "text-text-secondary" },
    { label: "Calls Completed", value: k.callsCompleted.total, icon: "call_made", iconClass: "text-on-success-container", sub: `${k.callsCompleted.responseRate} response today`, subClass: "text-on-success-container" },
    { label: "Pending Follow-ups", value: k.pendingFollowUps.total, icon: "schedule", iconClass: "text-primary", sub: `Next batch ${k.pendingFollowUps.nextBatch}`, subClass: "text-text-secondary" },
    { label: "Missed Calls", value: k.missedCalls, icon: "phone_missed", iconClass: "text-on-warning-container", sub: "Auto-retry queued", subClass: "text-on-warning-container" },
  ];

  return (
    <>
      <div className="flex flex-wrap items-center justify-between gap-gutter-md">
        <div>
          <h1 className="font-headline text-headline-lg text-on-surface">Clinical Overview</h1>
          <p className="text-body-md text-text-secondary">Antenatal &amp; post-discharge voice follow-up operations</p>
        </div>
        <div className="flex flex-wrap items-center gap-gutter-sm w-full sm:w-auto">
          <Link href="/follow-ups" className={button.secondary}>
            <Icon name="schedule_send" size={18} />
            Schedule Follow-up
          </Link>
          <Link href="/patients?register=1" className={button.primary}>
            <Icon name="person_add" size={18} />
            Register Patient
          </Link>
        </div>
      </div>

      <section aria-label="Operational metrics" className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-6 gap-gutter-md">
        {kpis.map((c) => (
          <article key={c.label} className={`${card} p-gutter-md flex flex-col justify-between gap-gutter-sm`}>
            <div className="flex items-center justify-between">
              <span className="font-label text-label-md text-text-secondary">{c.label}</span>
              <Icon name={c.icon} size={18} className={c.iconClass} />
            </div>
            <div className="font-headline text-headline-lg text-on-surface tabular-nums">{c.value}</div>
            <span className={`text-body-sm ${c.subClass}`}>{c.sub}</span>
          </article>
        ))}
        <Link
          href="/alerts"
          className="bg-critical-container border border-critical/30 rounded-md p-gutter-md flex flex-col justify-between gap-gutter-sm hover:border-critical/60 transition-colors duration-state-change"
        >
          <div className="flex items-center justify-between">
            <span className="font-label text-label-md text-on-critical-container">Open Clinical Alerts</span>
            <Icon name="warning" size={18} className="text-critical" />
          </div>
          <div className="font-headline text-headline-lg text-on-critical-container tabular-nums">{k.openAlerts.total}</div>
          <span className="text-body-sm text-on-critical-container">
            {k.openAlerts.critical} Critical • {k.openAlerts.review} Review
          </span>
        </Link>
      </section>

      <section className="grid grid-cols-1 lg:grid-cols-12 gap-gutter-lg items-stretch">
        <article className={`lg:col-span-7 ${card} p-gutter-lg flex flex-col justify-between gap-gutter-md`}>
          <header className="flex flex-wrap items-center justify-between gap-gutter-sm">
            <div>
              <h2 className="font-headline text-headline-md text-on-surface">Follow-up Call Activity (7 Days)</h2>
              <p className="text-body-sm text-text-secondary">Automated voice check-ins completed vs. missed or unreached</p>
            </div>
            <div className="flex items-center gap-gutter-md">
              <span className="inline-flex items-center gap-1.5 text-label-sm font-label text-on-surface">
                <span className="w-2.5 h-2.5 rounded-sm bg-primary" /> Completed
              </span>
              <span className="inline-flex items-center gap-1.5 text-label-sm font-label text-text-secondary">
                <span className="w-2.5 h-2.5 rounded-sm bg-soft-blush border border-berry-accent" /> Missed
              </span>
            </div>
          </header>

          <div role="img" aria-label={`Bar chart of completed and missed calls over 7 days. ${stats.activity.map((a) => `${a.day}: ${a.completed} completed, ${a.missed} missed`).join("; ")}.`} className="w-full pt-2">
            <div className="grid grid-cols-7 gap-3 items-end h-44 border-b border-outline-variant pb-2">
              {stats.activity.map((a) => (
                <div key={a.day} className="flex flex-col items-center gap-1 h-full justify-end">
                  <div className="w-full max-w-[36px] flex flex-col gap-0.5 items-center">
                    <div className="w-full bg-soft-blush border border-berry-accent/40 rounded-t-sm" style={{ height: `${a.missed * 1.4}px` }} title={`${a.missed} missed`} />
                    <div className={`w-full rounded-b-sm ${a.today ? "bg-secondary-berry" : "bg-primary"}`} style={{ height: `${(a.completed / maxCompleted) * 128}px` }} title={`${a.completed} completed`} />
                  </div>
                </div>
              ))}
            </div>
            <div className="grid grid-cols-7 gap-3 pt-2 text-center">
              {stats.activity.map((a) => (
                <span key={a.day} className={`font-label text-label-sm ${a.today ? "text-primary" : "text-text-secondary"}`}>
                  {a.day}
                </span>
              ))}
            </div>
          </div>

          <div className="grid grid-cols-3 gap-gutter-md pt-gutter-sm border-t border-outline-variant">
            {[
              ["Answer Rate", stats.answerRate],
              ["Avg. Call Duration", stats.avgCallDuration],
              ["Median Alert Review", stats.medianAlertReview],
            ].map(([l, v]) => (
              <div key={l}>
                <div className="font-label text-label-sm text-text-secondary">{l}</div>
                <div className="font-headline text-headline-md text-on-surface tabular-nums">{v}</div>
              </div>
            ))}
          </div>
        </article>

        <article className={`lg:col-span-5 ${card} p-gutter-lg flex flex-col gap-gutter-md`}>
          <header className="flex items-center justify-between">
            <div>
              <h2 className="font-headline text-headline-md text-on-surface">Patients Requiring Attention</h2>
              <p className="text-body-sm text-text-secondary">Triggered by clinician-approved symptom rules</p>
            </div>
            <Link href="/alerts" className="font-label text-label-md text-primary hover:underline">
              View all
            </Link>
          </header>
          <div className="flex flex-col gap-gutter-sm">
            {alerts.length === 0 && <p className="text-body-md text-text-secondary">No open alerts. Every patient&apos;s latest check-in passed the danger-sign rules.</p>}
            {alerts.map((a) => {
              const critical = a.level === "critical";
              return (
                <Link
                  key={a.id}
                  href={`/alerts/${a.id}`}
                  className={`p-3 rounded border flex flex-col gap-1.5 transition-colors duration-state-change ${
                    critical ? "border-critical/30 bg-critical-container/50 hover:bg-critical-container" : "border-outline-variant bg-surface hover:bg-soft-blush/40"
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-label text-label-lg text-on-surface">
                      {a.patientName} • <span className={`font-mono text-mono-sm ${critical ? "text-on-critical-container" : "text-text-secondary"}`}>{a.patientRef}</span>
                    </span>
                    <Pill tone={critical ? "critical" : "warning"}>{critical ? "Critical" : "Review"}</Pill>
                  </div>
                  <p className="text-body-sm text-on-surface">{a.callSummary}</p>
                  <span className={`font-mono text-mono-sm ${critical ? "text-on-critical-container" : "text-text-secondary"}`}>{a.assignedSummary}</span>
                </Link>
              );
            })}
          </div>
        </article>
      </section>

      <section className="grid grid-cols-1 lg:grid-cols-12 gap-gutter-lg items-stretch">
        <article className={`lg:col-span-7 ${card} overflow-hidden flex flex-col`}>
          <header className="px-gutter-lg py-gutter-md border-b border-outline-variant flex items-center justify-between">
            <h2 className="font-headline text-headline-md text-on-surface">Recent Patient Calls</h2>
            <Link href="/calls" className="font-label text-label-md text-primary hover:underline">
              Call log
            </Link>
          </header>
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse">
              <thead className="bg-surface-subtle border-b border-outline-variant">
                <tr>
                  {["Patient", "Purpose", "Time", "Outcome"].map((h) => (
                    <th key={h} scope="col" className="px-gutter-md py-2.5 font-label text-label-md text-on-surface">
                      {h}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody className="divide-y divide-outline-variant">
                {stats.recentCalls.length === 0 && (
                  <tr>
                    <td colSpan={4} className="px-gutter-md py-gutter-lg text-center text-body-md text-text-secondary">
                      No calls yet.
                    </td>
                  </tr>
                )}
                {stats.recentCalls.map((c) => (
                  <tr key={c.patientName + c.time} className="hover:bg-surface">
                    <td className="px-gutter-md py-3 text-body-md font-semibold text-on-surface">{c.patientName}</td>
                    <td className="px-gutter-md py-3 text-body-sm text-text-secondary">{c.purpose}</td>
                    <td className="px-gutter-md py-3 font-mono text-mono-sm text-text-secondary tabular-nums">{c.time}</td>
                    <td className="px-gutter-md py-3">
                      <Pill tone={c.outcome.tone}>{c.outcome.label}</Pill>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </article>

        <article className={`lg:col-span-5 ${card} p-gutter-lg flex flex-col gap-gutter-md`}>
          <header className="flex items-center justify-between">
            <h2 className="font-headline text-headline-md text-on-surface">Upcoming Appointments</h2>
            <Link href="/appointments" className="font-label text-label-md text-primary hover:underline">
              Calendar
            </Link>
          </header>
          <div className="flex flex-col divide-y divide-outline-variant">
            {upcoming.length === 0 && <p className="text-body-md text-text-secondary">{appts.available ? "No upcoming appointments." : "Appointments appear on each patient's profile."}</p>}
            {upcoming.map((a) => (
              <div key={a.id} className="py-3 first:pt-0 last:pb-0 flex items-center justify-between gap-3">
                <div>
                  <div className="font-label text-label-lg text-on-surface">{a.patientName}</div>
                  <div className="text-body-sm text-text-secondary">{a.visitType}</div>
                </div>
                <div className="text-right">
                  <div className={`font-mono text-mono-sm tabular-nums ${a.date === TODAY ? "text-primary" : "text-on-surface"}`}>{a.whenLabel.replace(" WAT", "")}</div>
                  <div className="text-body-sm text-text-secondary">{a.reminder.label}</div>
                </div>
              </div>
            ))}
          </div>
        </article>
      </section>
    </>
  );
}
