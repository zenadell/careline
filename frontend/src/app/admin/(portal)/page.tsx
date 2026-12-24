import Link from "next/link";
import { FacilityActions } from "@/components/admin/FacilityActions";
import { Card, CardHeader, PairedBars, RingStat, StatCard, StatusDot } from "@/components/dashboard/widgets";
import { Icon } from "@/components/ui/Icon";
import { PageHeader } from "@/components/ui/PageHeader";
import { button } from "@/components/ui/button";
import { facilityTypeLabel, getAdminStats, getServices, listFacilities } from "@/lib/api/admin";
import { fmtDateTime } from "@/lib/api/map";

export const instant = false;
export const metadata = { title: "Admin dashboard — CareLine" };

const pct = (n: number, d: number) => `${Math.round((n / Math.max(1, d)) * 100)}%`;

export default async function AdminHome() {
  const [s, facilities, svc] = await Promise.all([getAdminStats(), listFacilities(), getServices()]);
  const approved = facilities.filter((f) => f.status === "approved");
  const pending = facilities.filter((f) => f.status === "pending");
  const callTotal = Object.values(s.calls).reduce((a, b) => a + b, 0);
  const completed = s.calls.completed ?? 0;
  const missed = (s.calls.no_answer ?? 0) + (s.calls.failed ?? 0) + (s.calls.busy ?? 0);
  const inFlight = callTotal - completed - missed;
  const openAlerts = Object.entries(s.alerts)
    .filter(([k]) => !k.endsWith(":resolved"))
    .reduce((a, [, v]) => a + v, 0);
  const median = s.median_minutes_to_ack;

  const services = [
    { label: "Database", ok: svc.database.ok, note: svc.database.ok ? "Responding" : "Not reachable", icon: "database" },
    { label: "Telephony", ok: svc.telephony.configured, note: `${svc.telephony.provider} · ${svc.telephony.calls_last_24h} calls today`, icon: "call" },
    { label: "SMS", ok: svc.sms.codes && !svc.sms.last_error, note: svc.sms.last_error ?? (svc.sms.codes ? `Sign-in codes are sent${svc.sms.alerts ? ", and red alerts to the clinic" : ""}` : "Not connected: sign-in codes show on the screen"), icon: "sms" },
    { label: "Call scheduler", ok: svc.scheduler.enabled && !svc.scheduler.last_error, note: svc.scheduler.last_error ?? (svc.scheduler.last_run ? `Last run ${fmtDateTime(svc.scheduler.last_run)}` : "Not run yet"), icon: "schedule" },
    { label: "Voice agent", ok: svc.voice_agent.service_token_set, note: svc.voice_agent.service_token_set ? (svc.voice_agent.place === "server" ? "Runs on LiveKit's server" : "Runs beside the backend") : "Service token missing", icon: "graphic_eq" },
    { label: "Rules engine", ok: true, note: svc.rules_engine.version, icon: "rule" },
  ];
  const healthy = services.filter((x) => x.ok).length;

  return (
    <>
      <PageHeader
        title="Platform overview"
        description="Every facility on CareLine — onboarding, activity and service health"
        actions={
          <>
            <Link href="/admin/audit" className={button.secondary}>
              <Icon name="history" size={18} /> Audit log
            </Link>
            <Link href="/admin/facilities?status=pending" className={button.primary}>
              <Icon name="domain_add" size={18} /> Review requests
            </Link>
          </>
        }
      />

      <div className="grid grid-cols-1 xl:grid-cols-12 gap-5 items-start">
        <div className="xl:col-span-8 flex flex-col gap-5">
          <section aria-label="Key figures" className="grid grid-cols-1 sm:grid-cols-2 gap-5">
            <StatCard hero icon="domain" label="Live facilities" value={s.hospitals.approved ?? 0} caption="approved and running" chip={{ text: `${s.hospitals.pending ?? 0} waiting`, tone: "neutral" }} href="/admin/facilities" />
            <StatCard icon="pregnant_woman" label="Active patients" value={s.patients_active} caption={`${s.pregnancies_active} active pregnancies`} chip={{ text: "All facilities", tone: "neutral" }} delay={0.05} />
            <StatCard icon="call" label="Calls in 24 hours" value={s.calls_last_24h} caption={`${callTotal} calls all time`} chip={{ text: `${pct(completed, callTotal)} answered`, tone: completed >= missed ? "up" : "down" }} delay={0.1} />
            <StatCard
              icon="timer"
              label="Median time to acknowledge"
              value={median == null ? 0 : Math.round(median)}
              caption={median == null ? "no alerts acknowledged yet" : "minutes from alert to a nurse"}
              chip={openAlerts ? { text: `${openAlerts} open alerts`, tone: "alert" } : { text: "No open alerts", tone: "up" }}
              delay={0.15}
            />
          </section>

          <Card delay={0.2} className="flex flex-col gap-4">
            <CardHeader title="Facility activity" subtitle="Active patients vs voice calls, per approved facility" />
            {approved.length ? (
              <PairedBars aLabel="Patients" bLabel="Calls" data={approved.map((f, i) => ({ label: f.name.split(" ").slice(0, 2).join(" "), a: f.patients, b: f.calls, highlight: i === 0 }))} />
            ) : (
              <p className="text-body-md text-text-secondary">No approved facilities yet.</p>
            )}
          </Card>
        </div>

        <div className="xl:col-span-4 grid grid-cols-1 md:grid-cols-2 xl:grid-cols-1 gap-5">
          <Card delay={0.1} className="flex flex-col gap-4">
            <CardHeader title="Call outcomes" subtitle="All voice check-ins so far" />
            <RingStat
              total={callTotal}
              totalLabel="calls placed"
              chip={{ text: `${pct(completed, callTotal)} reached`, tone: "up" }}
              rows={[
                { label: "Answered", value: completed, icon: "call", chip: { text: pct(completed, callTotal), tone: "up" } },
                { label: "Not reached", value: missed, icon: "phone_missed", chip: { text: pct(missed, callTotal), tone: missed ? "down" : "neutral" } },
                { label: "In progress", value: inFlight, icon: "ring_volume", chip: { text: pct(inFlight, callTotal), tone: "neutral" } },
              ]}
            />
          </Card>

          <Card delay={0.18} className="flex flex-col gap-4">
            <CardHeader title="Service health" subtitle={`${healthy} of ${services.length} services healthy`} />
            <ul className="flex flex-col gap-2.5">
              {services.map((x) => (
                <li key={x.label} className="flex items-center gap-3 rounded-2xl bg-canvas-raised border border-outline-variant/60 p-3">
                  <span className="cl-icon-tile !w-9 !h-9 !rounded-xl text-primary bg-surface-card">
                    <Icon name={x.icon} size={18} />
                  </span>
                  <span className="flex-1 min-w-0">
                    <span className="block font-label text-label-lg text-on-surface">{x.label}</span>
                    <span className="block text-body-sm text-text-secondary truncate">{x.note}</span>
                  </span>
                  <StatusDot ok={x.ok} label={x.ok ? "OK" : "Check"} />
                </li>
              ))}
            </ul>
          </Card>
        </div>
      </div>

      <Card delay={0.25} className="flex flex-col gap-4">
        <CardHeader
          title="Waiting for approval"
          subtitle="New facilities can't sign in until you approve them"
          right={
            <Link href="/admin/facilities" className="font-label text-label-md text-primary hover:underline whitespace-nowrap">
              All facilities
            </Link>
          }
        />
        {pending.length === 0 ? (
          <div className="flex items-center gap-3 rounded-2xl bg-success-container/60 p-4">
            <Icon name="verified" className="text-success" />
            <p className="text-body-md text-on-success-container">You&apos;re all caught up — no facilities are waiting.</p>
          </div>
        ) : (
          <ul className="grid grid-cols-1 lg:grid-cols-2 gap-3">
            {pending.map((f) => (
              <li key={f.id} className="flex flex-wrap items-center gap-3 rounded-2xl border border-outline-variant bg-canvas-raised p-4">
                <span className="cl-icon-tile text-primary bg-soft-blush/60">
                  <Icon name="local_hospital" size={22} />
                </span>
                <span className="flex-1 min-w-[12rem]">
                  <span className="block font-label text-label-lg text-on-surface">{f.name}</span>
                  <span className="block text-body-sm text-text-secondary">
                    {facilityTypeLabel(f.facility_type)} · {[f.lga, f.state].filter(Boolean).join(", ")} · requested {fmtDateTime(f.created_at)}
                  </span>
                </span>
                <FacilityActions id={f.id} name={f.name} status={f.status} />
              </li>
            ))}
          </ul>
        )}
      </Card>
    </>
  );
}
