import Link from "next/link";
import { ActivityCard } from "@/components/dashboard/ActivityCard";
import { BubbleCluster, Card, CardHeader, Chip, RingStat, StatCard } from "@/components/dashboard/widgets";
import { RingHere } from "@/components/hospital/RingHere";
import { Icon } from "@/components/ui/Icon";
import { PageHeader } from "@/components/ui/PageHeader";
import { Pill } from "@/components/ui/Pill";
import { button } from "@/components/ui/button";
import { getCurrentUser, getDashboard, listAlerts } from "@/lib/api";

/** Shows a signed-in person's own data, so it waits for the backend (no static shell). */
export const instant = false;

export const metadata = { title: "Dashboard — CareLine" };

export default async function OverviewPage() {
  const [stats, alerts, me] = await Promise.all([getDashboard(), listAlerts(), getCurrentUser()]);
  const k = stats.kpis;
  const c = stats.charts;
  const tri = c.trimesters;
  const pregnant = tri.t1 + tri.t2 + tri.t3;
  const share = (n: number) => `${Math.round((n / Math.max(1, pregnant + tri.postnatal)) * 100)}%`;

  return (
    <>
      <PageHeader
        title="Dashboard"
        description="Antenatal & postnatal voice follow-up at a glance"
        actions={
          <>
            <Link href="/follow-ups" className={button.secondary}>
              <Icon name="schedule_send" size={18} />
              Schedule call
            </Link>
            <Link href="/patients?register=1" className={button.primary}>
              <Icon name="person_add" size={18} />
              Register patient
            </Link>
          </>
        }
      />

      {me.permissions.includes("alerts:act") && <RingHere />}

      <div className="grid grid-cols-1 xl:grid-cols-12 gap-5 items-start">
        <div className="xl:col-span-8 flex flex-col gap-5">
          <section aria-label="Key figures" className="grid grid-cols-1 sm:grid-cols-2 gap-5">
            <StatCard hero icon="pregnant_woman" label="Active patients" value={k.actively.total} caption="mothers being followed" chip={{ text: `${k.actively.anc} antenatal`, tone: "neutral" }} href="/patients" />
            <StatCard
              icon="call"
              label="Calls answered"
              value={c.answeredLast7}
              caption="in the last 7 days"
              chip={c.answeredTrend == null ? { text: `${stats.answerRate} answer rate`, tone: "neutral" } : { text: `${c.answeredTrend > 0 ? "+" : ""}${c.answeredTrend}%`, tone: c.answeredTrend >= 0 ? "up" : "down" }}
              href="/calls"
              delay={0.05}
            />
            <StatCard
              icon="e911_emergency"
              label="Open alerts"
              value={k.openAlerts.total}
              caption={`${k.openAlerts.critical} urgent • ${k.openAlerts.review} review`}
              chip={k.openAlerts.critical > 0 ? { text: "Needs action", tone: "alert" } : { text: "All clear", tone: "up" }}
              href="/alerts"
              delay={0.1}
            />
            <StatCard
              icon="phone_callback"
              label="Calls scheduled"
              value={k.pendingFollowUps.total}
              caption={k.pendingFollowUps.total ? `next ${k.pendingFollowUps.nextBatch}` : "nothing queued"}
              chip={{ text: `${c.dueToday} due today`, tone: "neutral" }}
              href="/follow-ups"
              delay={0.15}
            />
          </section>

          <Card delay={0.2}>
            <ActivityCard days={c.days} weeks={c.weeks} />
          </Card>
        </div>

        <div className="xl:col-span-4 grid grid-cols-1 md:grid-cols-2 xl:grid-cols-1 gap-5">
          <Card delay={0.1} className="flex flex-col gap-4">
            <CardHeader title="Pregnancy journey" subtitle="Active patients by stage" />
            <RingStat
              total={pregnant}
              totalLabel="pregnant now"
              chip={tri.postnatal ? { text: `+${tri.postnatal} postnatal`, tone: "neutral" } : undefined}
              rows={[
                { label: "3rd trimester", value: tri.t3, icon: "child_friendly", chip: { text: share(tri.t3), tone: "neutral" } },
                { label: "2nd trimester", value: tri.t2, icon: "favorite", chip: { text: share(tri.t2), tone: "neutral" } },
                { label: "1st trimester", value: tri.t1, icon: "spa", chip: { text: share(tri.t1), tone: "neutral" } },
                ...(tri.postnatal ? [{ label: "Postnatal", value: tri.postnatal, icon: "stroller", chip: { text: share(tri.postnatal), tone: "neutral" as const } }] : []),
              ]}
            />
          </Card>
          <Card delay={0.18} className="flex flex-col gap-4">
            <CardHeader title="Call languages" subtitle="Patients by preferred language" />
            <BubbleCluster items={c.languages} />
          </Card>
        </div>
      </div>

      <div className="grid grid-cols-1 xl:grid-cols-12 gap-5 items-start">
        <Card delay={0.25} className="xl:col-span-7 flex flex-col gap-4">
          <CardHeader
            title="Needs attention"
            subtitle="Raised by clinician-approved symptom rules"
            right={
              <Link href="/alerts" className="font-label text-label-md text-primary hover:underline whitespace-nowrap">
                View all
              </Link>
            }
          />
          {alerts.length === 0 && (
            <div className="flex items-center gap-3 rounded-2xl bg-success-container/60 p-4">
              <Icon name="verified" className="text-success" />
              <p className="text-body-md text-on-success-container">No open alerts. Every latest check-in passed the danger-sign rules.</p>
            </div>
          )}
          <ul className="flex flex-col gap-2.5">
            {alerts.slice(0, 5).map((a) => {
              const crit = a.level === "critical";
              return (
                <li key={a.id}>
                  <Link
                    href={`/alerts/${a.id}`}
                    className={`group flex items-center gap-3 rounded-2xl border p-3 transition-all hover:-translate-y-0.5 hover:shadow-[0_14px_28px_-20px_var(--color-glow)] ${
                      crit ? "border-critical/25 bg-critical-container/45" : "border-outline-variant bg-canvas-raised"
                    }`}
                  >
                    <span className={`w-10 h-10 rounded-xl flex items-center justify-center shrink-0 ${crit ? "bg-critical text-on-critical" : "bg-warning-container text-on-warning-container"}`}>
                      <Icon name={crit ? "emergency" : "rate_review"} size={20} />
                    </span>
                    <span className="flex-1 min-w-0">
                      <span className="flex items-center gap-2">
                        <span className="font-label text-label-lg text-on-surface truncate">{a.patientName}</span>
                        <span className="font-mono text-mono-sm text-text-secondary">{a.patientRef}</span>
                      </span>
                      <span className="block text-body-sm text-text-secondary truncate">{a.title}</span>
                    </span>
                    <span className="hidden sm:flex flex-col items-end gap-1">
                      <Pill tone={crit ? "critical" : "warning"}>{crit ? "Urgent" : "Review"}</Pill>
                      <span className="text-[11px] text-text-secondary">{a.detected}</span>
                    </span>
                    <Icon name="chevron_right" className="text-text-secondary transition-transform group-hover:translate-x-0.5" />
                  </Link>
                </li>
              );
            })}
          </ul>
        </Card>

        <Card delay={0.3} className="xl:col-span-5 flex flex-col gap-4">
          <CardHeader
            title="Recent calls"
            subtitle={`Answer rate ${stats.answerRate} • avg ${stats.avgCallDuration}`}
            right={
              <Link href="/calls" className="font-label text-label-md text-primary hover:underline whitespace-nowrap">
                Call log
              </Link>
            }
          />
          {stats.recentCalls.length === 0 && <p className="text-body-md text-text-secondary">No calls yet.</p>}
          <ul className="flex flex-col divide-y divide-outline-variant/70">
            {stats.recentCalls.map((r, i) => (
              <li key={i} className="flex items-center gap-3 py-2.5 first:pt-0 last:pb-0">
                <span className="w-9 h-9 rounded-full bg-soft-blush text-primary flex items-center justify-center shrink-0">
                  <Icon name="call" size={18} />
                </span>
                <span className="flex-1 min-w-0">
                  <span className="block font-label text-label-lg text-on-surface truncate">{r.patientName}</span>
                  <span className="block text-body-sm text-text-secondary">
                    {r.purpose} • {r.time}
                  </span>
                </span>
                <Chip tone={r.outcome.tone === "success" ? "up" : r.outcome.tone === "critical" ? "down" : "neutral"}>{r.outcome.label}</Chip>
              </li>
            ))}
          </ul>
        </Card>
      </div>
    </>
  );
}
