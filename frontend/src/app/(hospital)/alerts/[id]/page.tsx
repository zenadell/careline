import Link from "next/link";
import { notFound } from "next/navigation";
import { AlertNotes } from "@/components/hospital/AlertNotes";
import { Pill } from "@/components/ui/Pill";
import { button } from "@/components/ui/button";
import { getAlert, getCurrentUser } from "@/lib/api";

/** Shows a signed-in person's own data, so it waits for the backend (no static shell). */
export const instant = false;

export async function generateMetadata({ params }: PageProps<"/alerts/[id]">) {
  const { id } = await params;
  const a = await getAlert(id);
  return { title: `${a?.patientName ?? "Alert"} — Clinical Alert — CareLine` };
}

export default async function AlertDetailPage({ params }: PageProps<"/alerts/[id]">) {
  const { id } = await params;
  const alert = await getAlert(id);
  if (!alert) notFound();
  const me = await getCurrentUser();
  const crit = alert.level === "critical";
  const card = "cl-card p-5 flex flex-col gap-gutter-md";
  const lbl = "font-label text-label-sm text-text-secondary";

  return (
    <>
      <nav aria-label="Breadcrumb" className="text-body-sm text-text-secondary">
        <Link href="/alerts" className="text-primary hover:underline">Clinical Alerts</Link> / {alert.ref}
      </nav>

      <section className={`p-5 rounded-2xl border flex flex-wrap items-center justify-between gap-gutter-md ${crit ? "border-critical/40 bg-critical-container/50" : "border-warning/40 bg-warning-container/50"}`}>
        <div className="flex flex-col gap-1">
          <div className="flex flex-wrap items-center gap-2.5">
            <span className={`inline-flex items-center px-2.5 py-0.5 rounded-full text-label-sm font-label ${crit ? "bg-critical text-on-critical" : "bg-warning text-on-warning"}`}>
              {crit ? "Critical / Urgent" : "Requires Clinical Review"}
            </span>
            <span className={`font-mono text-mono-sm ${crit ? "text-on-critical-container" : "text-on-warning-container"}`}>
              {alert.ref}{alert.source === "call" && ` • Rule ${alert.ruleCode}`}
            </span>
            <Pill tone={alert.status.tone}>{alert.status.label}</Pill>
          </div>
          <h1 className="font-headline text-headline-lg text-on-surface">
            {alert.patientName} — {alert.title}
          </h1>
          <p className="text-body-md text-on-surface">{alert.source === "call" ? `Detected ${alert.detected} during an automated CareLine call.` : `Requested ${alert.detected} from her phone portal.`} Assigned to {alert.worker}.</p>
        </div>
        {alert.patientId && (
          <Link href={`/patients/${alert.patientId}`} className={button.secondary}>
            View Full Patient Profile
          </Link>
        )}
      </section>

      <section className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
        <div className="lg:col-span-7 flex flex-col gap-gutter-md">
          <article className={card}>
            <h2 className="font-headline text-[17px] leading-6 text-on-surface">Why This Alert Was Raised</h2>
            <p className="text-body-md text-on-surface">{alert.explanation}</p>
            <div className="flex flex-wrap gap-2">
              {alert.symptomChips.map((c) => (
                <span key={c} className={`px-3 py-1 rounded-full text-label-md font-label ${crit ? "bg-critical-container text-on-critical-container" : "bg-warning-container text-on-warning-container"}`}>
                  {c}
                </span>
              ))}
            </div>
            {alert.source === "call" && (
              <div className="p-3 rounded-xl bg-surface-subtle border border-outline-variant">
                <div className="font-label text-label-sm text-on-surface">Clinical Rule Reference</div>
                <div className="font-mono text-mono-md text-on-surface">
                  {alert.ruleCode} • {alert.ruleProtocol}
                </div>
              </div>
            )}
            <p className="text-body-sm text-text-secondary">CareLine supports clinical review; it does not diagnose. Please assess the patient directly.</p>
          </article>

          <article className={card}>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="font-headline text-[17px] leading-6 text-on-surface">{alert.source === "call" ? "Relevant Call Excerpt" : "Her Message"}</h2>
              {alert.callId && (
                <Link href={`/calls?call=${alert.callId}`} className="font-label text-label-md text-primary hover:underline">
                  Open full call
                </Link>
              )}
            </div>
            {alert.excerpt.length === 0 && <p className="text-body-md text-text-secondary">{alert.source === "callback_request" && alert.callSummary === alert.explanation ? "She did not leave a message." : alert.callSummary}</p>}
            {alert.excerpt.map((l) => (
              <div key={l.label + l.time} className={`p-3 rounded-xl ${l.flagged ? "bg-critical-container/40 border border-critical/30" : "bg-surface-subtle"}`}>
                <div className={`font-label text-label-sm mb-1 ${l.flagged ? "text-on-critical-container" : "text-primary"}`}>
                  {l.label} • {l.time}
                </div>
                <p className="text-body-md text-on-surface">“{l.text}”</p>
              </div>
            ))}
          </article>
        </div>

        <div className="lg:col-span-5 flex flex-col gap-gutter-md">
          <article className="cl-card p-5 flex flex-col gap-3">
            <h2 className="font-headline text-[17px] leading-6 text-on-surface border-b border-outline-variant pb-2">Patient &amp; Location Details</h2>
            <dl className="grid grid-cols-1 gap-2.5">
              <div>
                <dt className={lbl}>Hospital Number</dt>
                <dd className="font-mono text-mono-md text-on-surface">{alert.patientRef}</dd>
              </div>
              {alert.patientContact && (
                <>
                  <div>
                    <dt className={lbl}>Phone Number</dt>
                    <dd>
                      <a href={`tel:${alert.patientContact.phone.replace(/\s/g, "")}`} className="font-mono text-mono-md text-primary hover:underline">
                        {alert.patientContact.phone}
                      </a>
                    </dd>
                  </div>
                  <div>
                    <dt className={lbl}>Address on File</dt>
                    <dd className="text-body-md text-on-surface">{alert.patientContact.address}</dd>
                  </div>
                </>
              )}
              {alert.location && (
                <div>
                  <dt className={lbl}>Location Given on the Call</dt>
                  <dd className="text-body-md text-on-surface">{alert.location}</dd>
                </div>
              )}
              {alert.emergencyContact && (
                <div>
                  <dt className={lbl}>Emergency Contact</dt>
                  <dd className="text-body-md text-on-surface">
                    {alert.emergencyContact.name}
                    {alert.emergencyContact.relationship && ` (${alert.emergencyContact.relationship})`} •{" "}
                    <a href={`tel:${alert.emergencyContact.phone.replace(/\s/g, "")}`} className="font-mono text-primary hover:underline">
                      {alert.emergencyContact.phone}
                    </a>
                  </dd>
                </div>
              )}
              {alert.notifications && alert.notifications.length > 0 && (
                <div>
                  <dt className={lbl}>Notifications Sent</dt>
                  <dd className="text-body-sm text-on-surface">
                    <ul className="list-disc pl-5">
                      {alert.notifications.map((n) => (
                        <li key={n}>{n}</li>
                      ))}
                    </ul>
                  </dd>
                </div>
              )}
            </dl>
          </article>

          <AlertNotes alert={alert} canAct={me.permissions.includes("alerts:act")} />
        </div>
      </section>
    </>
  );
}
