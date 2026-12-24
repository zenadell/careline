import Link from "next/link";
import { notFound } from "next/navigation";
import { AlertNotes } from "@/components/hospital/AlertNotes";
import { CallHerButton } from "@/components/hospital/CallHerButton";
import { ToDo } from "@/components/hospital/CaseReportCard";
import { KeepFresh } from "@/components/hospital/KeepFresh";
import { Pill } from "@/components/ui/Pill";
import { button } from "@/components/ui/button";
import { Icon } from "@/components/ui/Icon";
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
  const h2 = "font-headline text-[17px] leading-6 text-on-surface";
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
          <p className="text-body-md text-on-surface">{alert.source === "call" ? `Detected ${alert.detected} during an automated CareLine call.` : alert.source === "referral" ? `Sent to you ${alert.detected}: you are the hospital nearest to her. She is a patient of ${alert.fromFacility}.` : `Requested ${alert.detected} from her phone portal.`} {alert.worker === "Unassigned" ? "Not assigned to anybody yet." : `Assigned to ${alert.worker}.`}</p>
        </div>
        {alert.patientId && (
          <div className="flex flex-wrap gap-2">
            {me.permissions.includes("alerts:act") && <CallHerButton patientId={alert.patientId} name={alert.patientName} />}
            <Link href={`/patients/${alert.patientId}`} className={button.secondary}>
              View Full Patient Profile
            </Link>
          </div>
        )}
      </section>

      {alert.takeCharge && (
        <section role="alert" className="p-5 rounded-2xl bg-critical text-on-critical flex items-start gap-3">
          <Icon name="emergency" size={28} className="shrink-0" />
          <div>
            <h2 className="font-headline text-headline-md">Please take charge now</h2>
            <p className="text-body-lg">{alert.gettingThere?.label}. She has a danger sign and cannot come by herself. Call her, and find a way to get her {alert.goTo && !alert.goTo.here ? `to ${alert.goTo.name}` : "here"}.</p>
          </div>
        </section>
      )}

      <section className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
        <div className="lg:col-span-7 flex flex-col gap-gutter-md">
          {alert.toDo && alert.toDo.length > 0 && <ToDo steps={alert.toDo} />}
          <article className={card}>
            <h2 className="font-headline text-[17px] leading-6 text-on-surface">Why This Alert Was Raised</h2>
            <p className="text-body-md text-on-surface">{alert.explanation}</p>
            {alert.why?.map((w) => <p key={w} className="text-body-md text-on-surface">Why it matters: {w}.</p>)}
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

          {alert.said && alert.said.length > 0 ? (
            <article className={card}>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h2 className={h2}>What She Told CareLine</h2>
                {alert.callId && (
                  <Link href={`/calls?call=${alert.callId}`} className="font-label text-label-md text-primary hover:underline">
                    Open full call
                  </Link>
                )}
              </div>
              <ul className="flex flex-col gap-3">
                {alert.said.map((s) => (
                  <li key={s.sign + s.words} className="p-3 rounded-xl bg-surface-subtle border border-outline-variant flex flex-col gap-1">
                    <span className="font-label text-label-md text-on-surface">{s.sign}</span>
                    {s.words && <span className="text-body-md text-on-surface">“{s.words}”</span>}
                    {s.details.length > 0 && <span className="text-body-sm text-text-secondary">{s.details.join(" • ")}</span>}
                  </li>
                ))}
              </ul>
              {alert.denied && alert.denied.length > 0 && <p className="text-body-sm text-text-secondary">She does not have: {alert.denied.join(", ").toLowerCase()}.</p>}
              {alert.notAsked && alert.notAsked.length > 0 && <p className="text-body-sm text-text-secondary">Not asked on this call: {alert.notAsked.join(", ")}.</p>}
            </article>
          ) : (
            <article className={card}>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h2 className="font-headline text-[17px] leading-6 text-on-surface">{alert.source === "callback_request" ? "Her Message" : "Relevant Call Excerpt"}</h2>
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
                    {l.label}{l.time && ` • ${l.time}`}
                  </div>
                  <p className="text-body-md text-on-surface">“{l.text}”</p>
                </div>
              ))}
            </article>
          )}

          {alert.done && alert.done.length > 0 && (
            <article className={card}>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h2 className={h2}>What CareLine Did</h2>
                {alert.live && <KeepFresh />}
              </div>
              <ol className="flex flex-col gap-2.5">
                {alert.done.map((d, i) => (
                  <li key={i} className="flex gap-3">
                    <span className="font-mono text-mono-sm text-text-secondary shrink-0 w-20 pt-0.5">{d.time}</span>
                    <span className="text-body-md text-on-surface">{d.text}</span>
                  </li>
                ))}
              </ol>
            </article>
          )}

          {alert.familyCalls && alert.familyCalls.length > 0 && (
            <article className={card}>
              <h2 className={h2}>What {alert.emergencyContact?.name.split(" ")[0] ?? "Her Family"} Was Told</h2>
              {alert.familyCalls.map((c) => (
                <div key={c.id} className="flex flex-col gap-2">
                  <h3 className="font-label text-label-md text-on-surface">{c.title}</h3>
                  {c.summary && <p className="text-body-md text-on-surface">{c.summary}</p>}
                  {c.lines.map((l, i) => (
                    <div key={i} className={`p-3 rounded-xl ${l.speaker === "patient" ? "bg-soft-blush/50 border border-outline-variant" : "bg-surface-subtle"}`}>
                      <div className={`font-label text-label-sm mb-1 ${l.speaker === "patient" ? "text-dark-wine" : "text-primary"}`}>
                        {l.label} • {l.time}
                      </div>
                      <p className="text-body-md text-on-surface">“{l.text}”</p>
                    </div>
                  ))}
                </div>
              ))}
            </article>
          )}
        </div>

        <div className="lg:col-span-5 flex flex-col gap-gutter-md">
          {alert.gettingThere && (
            <article className="cl-card p-5 flex flex-col gap-3">
              <h2 className="font-headline text-[17px] leading-6 text-on-surface border-b border-outline-variant pb-2">Getting Her to a Hospital</h2>
              <Pill tone={alert.gettingThere.tone}>{alert.gettingThere.label}</Pill>
              {alert.goTo && !alert.goTo.here && (
                <p className="text-body-md text-on-surface">
                  She was sent to <strong>{alert.goTo.name}</strong>, the CareLine hospital nearest to where she is. It has what she told CareLine.{" "}
                  <a href={`tel:${alert.goTo.phone.replace(/\s/g, "")}`} className="font-mono text-primary hover:underline">
                    {alert.goTo.phone}
                  </a>
                </p>
              )}
              {alert.noPhoneLine && alert.emergencyContact && alert.state !== "resolved" && (
                <p className="text-body-sm text-text-secondary">
                  No phone line is connected yet, so {alert.emergencyContact.name.split(" ")[0]}&apos;s phone rings on{" "}
                  <a href="/family/login" target="_blank" className="text-primary hover:underline">the family page</a> ({alert.emergencyContact.phone}).
                </p>
              )}
              {alert.goTo?.here && <p className="text-body-md text-on-surface">She was told to come here{alert.source === "referral" ? ", because you are the nearest" : ", to you"}.</p>}
            </article>
          )}

          <article className="cl-card p-5 flex flex-col gap-3">
            <h2 className="font-headline text-[17px] leading-6 text-on-surface border-b border-outline-variant pb-2">Patient &amp; Location Details</h2>
            <dl className="grid grid-cols-1 gap-2.5">
              {alert.handover ? (
                <>
                  {alert.handover.facts.map(([k, v]) => (
                    <div key={k}>
                      <dt className={lbl}>{k}</dt>
                      <dd className="text-body-md text-on-surface">
                        {k === "Phone Number" ? (
                          <a href={`tel:${v.replace(/\s/g, "")}`} className="font-mono text-mono-md text-primary hover:underline">
                            {v}
                          </a>
                        ) : (
                          v
                        )}
                      </dd>
                    </div>
                  ))}
                  <div>
                    <dt className={lbl}>Her Own Clinic</dt>
                    <dd className="text-body-md text-on-surface">
                      {alert.fromFacility} •{" "}
                      <a href={`tel:${alert.handover.fromPhone.replace(/\s/g, "")}`} className="font-mono text-primary hover:underline">
                        {alert.handover.fromPhone}
                      </a>
                    </dd>
                  </div>
                </>
              ) : (
                <div>
                  <dt className={lbl}>Hospital Number</dt>
                  <dd className="font-mono text-mono-md text-on-surface">{alert.patientRef}</dd>
                </div>
              )}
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
              {!alert.done?.length && alert.notifications && alert.notifications.length > 0 && (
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
