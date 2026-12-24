import Link from "next/link";
import { Icon } from "@/components/ui/Icon";
import { Pill, toneText } from "@/components/ui/Pill";
import { PageHeader } from "@/components/ui/PageHeader";
import { button } from "@/components/ui/button";
import { PAGE_SIZE, Pager, pageParam } from "@/components/ui/Pager";
import { getDashboard, listAlertsPage } from "@/lib/api";

/** Shows a signed-in person's own data, so it waits for the backend (no static shell). */
export const instant = false;

export const metadata = { title: "Clinical Alert Centre — CareLine" };

export default async function AlertsPage({ searchParams }: PageProps<"/alerts">) {
  const page = pageParam((await searchParams).page);
  const [{ alerts, total }, dash] = await Promise.all([listAlertsPage(page, PAGE_SIZE), getDashboard()]);
  // Counts cover the whole queue, not just this page.
  const { critical, review } = dash.kpis.openAlerts;

  return (
    <>
      <PageHeader title="Clinical Alert Centre" description="Early-warning triage queue based on patient-reported symptoms" />

      <div className="p-3.5 rounded-2xl border border-outline-variant bg-soft-blush flex items-start gap-3">
        <Icon name="verified_user" className="text-primary mt-0.5 shrink-0" />
        <p className="text-body-sm text-on-soft-blush">
          <strong>Clinical Decision Support:</strong> CareLine AI extracts reported symptoms from voice calls to support review. All alerts are triggered by clinician-approved rules and require healthcare worker assessment—not an autonomous AI diagnosis. A &quot;Routine / No Current Alert&quot; status means no rule was triggered in the latest check-in, not proof that a patient is medically safe.
        </p>
      </div>

      <section aria-label="Alert summary" className="grid grid-cols-1 md:grid-cols-3 gap-gutter-md">
        <div className="p-gutter-md rounded-2xl border border-critical/30 bg-critical-container/50 flex items-center justify-between">
          <div>
            <div className="font-label text-label-md text-on-critical-container">Critical / Urgent</div>
            <div className="font-headline text-headline-lg text-on-critical-container tabular-nums">{critical}</div>
          </div>
          <Icon name="emergency" size={28} className="text-critical" />
        </div>
        <div className="p-gutter-md rounded-2xl border border-warning/30 bg-warning-container/60 flex items-center justify-between">
          <div>
            <div className="font-label text-label-md text-on-warning-container">Requires Clinical Review</div>
            <div className="font-headline text-headline-lg text-on-warning-container tabular-nums">{review}</div>
          </div>
          <Icon name="rate_review" size={28} className="text-on-warning-container" />
        </div>
        <div className="p-gutter-md cl-card flex items-center justify-between">
          <div>
            <div className="font-label text-label-md text-text-secondary">Routine / No Current Alert</div>
            <div className="font-headline text-headline-lg text-on-surface tabular-nums">{dash.routineNoAlert}</div>
          </div>
          <Icon name="check_circle" size={28} className="text-on-success-container" />
        </div>
      </section>

      <section aria-label="Alerts" className="flex flex-col gap-gutter-md">
        {alerts.length === 0 && (
          <p className="p-5 cl-card text-body-md text-text-secondary text-center">No open alerts right now.</p>
        )}
        {alerts.map((a) => {
          const crit = a.level === "critical";
          return (
            <article key={a.id} className={`cl-card p-5 transition-transform hover:-translate-y-0.5 flex flex-col gap-gutter-md ${crit ? "border-critical/40" : "border-outline-variant"}`}>
              <div className="flex flex-wrap items-start justify-between gap-gutter-sm">
                <div className="flex flex-wrap items-center gap-3">
                  <Pill tone={crit ? "critical" : "warning"} className="px-2.5 py-1">
                    {a.takeCharge ? "Take charge now" : crit ? "Critical / Urgent" : "Requires Clinical Review"}
                  </Pill>
                  <h2 className="font-headline text-headline-sm text-on-surface">{a.patientName}</h2>
                  <span className="font-mono text-mono-sm text-text-secondary">{a.patientRef}</span>
                </div>
                <span className="font-mono text-mono-sm text-text-secondary">Detected {a.detected}</span>
              </div>
              <div className="grid grid-cols-1 md:grid-cols-3 gap-gutter-md">
                <div>
                  <div className="font-label text-label-sm text-text-secondary">Alert Category</div>
                  <div className="text-body-md text-on-surface font-semibold">{a.category}</div>
                </div>
                <div>
                  <div className="font-label text-label-sm text-text-secondary">Reported Symptoms</div>
                  <div className={`text-body-md font-semibold ${crit ? "text-on-critical-container" : "text-on-warning-container"}`}>{a.symptoms}</div>
                </div>
                <div>
                  <div className="font-label text-label-sm text-text-secondary">Assigned Worker &amp; Status</div>
                  <div className="text-body-md text-on-surface">
                    {a.worker} • <span className={`font-semibold ${toneText[a.status.tone]}`}>{a.status.label}</span>
                  </div>
                </div>
              </div>
              {a.takeCharge && (
                <p className="p-3 rounded-xl bg-critical text-on-critical font-label text-label-lg flex items-center gap-2">
                  <Icon name="emergency" size={20} /> {a.gettingThere?.label}. Your team must reach her now.
                </p>
              )}
              {crit && !a.takeCharge && a.gettingThere && <p className={`text-body-md font-semibold ${toneText[a.gettingThere.tone]}`}>{a.gettingThere.label}</p>}
              {crit && <p className="text-body-md text-text-secondary">Call summary: {a.callSummary}</p>}
              <footer className="flex flex-wrap items-center justify-end gap-gutter-sm pt-2 border-t border-outline-variant">
                <Link href={`/alerts/${a.id}`} className={crit ? button.primary : button.secondary}>
                  {crit ? "Review & Respond" : "Open Alert Detail"}
                </Link>
              </footer>
            </article>
          );
        })}
        {(total > PAGE_SIZE || page > 1) && (
          <div className="cl-card overflow-hidden [&>nav]:border-t-0">
            <Pager page={page} total={total} basePath="/alerts" noun="open alerts" />
          </div>
        )}
      </section>
    </>
  );
}
