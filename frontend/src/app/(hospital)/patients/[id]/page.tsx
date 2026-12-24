import Link from "next/link";
import { notFound } from "next/navigation";
import { Icon } from "@/components/ui/Icon";
import { Pill } from "@/components/ui/Pill";
import { CaseReportCard } from "@/components/hospital/CaseReportCard";
import { CallHerButton } from "@/components/hospital/CallHerButton";
import { CallNowButton } from "@/components/hospital/CallNowButton";
import { PhoneCheck } from "@/components/hospital/PhoneCheck";
import { PregnancyMissing } from "@/components/hospital/PregnancyMissing";
import { AssignWorker } from "@/components/hospital/AssignWorker";
import { getCurrentUser, getPatient, listAssignableStaff } from "@/lib/api";
import type { TimelineEvent } from "@/lib/types";

/** Shows a signed-in person's own data, so it waits for the backend (no static shell). */
export const instant = false;

const iconFor: Record<TimelineEvent["kind"], { icon: string; chip: string; card: string }> = {
  alert: { icon: "warning", chip: "bg-critical-container text-critical", card: "border-critical/30 bg-critical-container/40" },
  call: { icon: "call_made", chip: "bg-soft-blush text-primary", card: "border-outline-variant bg-surface" },
  appointment: { icon: "event_available", chip: "bg-soft-blush text-primary", card: "border-outline-variant bg-surface" },
  missed: { icon: "phone_missed", chip: "bg-warning-container text-on-warning-container", card: "border-outline-variant bg-surface" },
  resolution: { icon: "task_alt", chip: "bg-success-container text-on-success-container", card: "border-outline-variant bg-surface" },
};

export async function generateMetadata({ params }: PageProps<"/patients/[id]">) {
  const { id } = await params;
  const p = await getPatient(id);
  return { title: `${p?.name ?? "Patient"} — CareLine` };
}

export default async function PatientProfilePage({ params }: PageProps<"/patients/[id]">) {
  const { id } = await params;
  const [p, me, staff] = await Promise.all([getPatient(id), getCurrentUser(), listAssignableStaff()]);
  if (!p) notFound();
  const canCall = me.permissions.includes("followups:write") && p.status.tone !== "neutral" && !!p.consentFlags?.automated_calls;
  const canTalk = me.permissions.includes("alerts:act") && p.status.tone !== "neutral";
  const initials = p.name.split(" ").map((n) => n[0]).slice(0, 2).join("");
  const card = "cl-card p-5 flex flex-col gap-gutter-md";
  const lbl = "font-label text-label-sm text-text-secondary";

  return (
    <>
      <nav aria-label="Breadcrumb" className="text-body-sm text-text-secondary">
        <Link href="/patients" className="text-primary hover:underline">Patients</Link> / {p.name}
      </nav>

      <section className="cl-card p-5 flex flex-wrap items-center justify-between gap-gutter-md">
        <div className="flex items-center gap-gutter-md">
          <div className="w-14 h-14 rounded-full bg-primary text-on-primary flex items-center justify-center text-headline-md font-headline shrink-0">{initials}</div>
          <div>
            <div className="flex flex-wrap items-center gap-2.5">
              <h1 className="font-headline text-headline-lg text-on-surface">{p.name}</h1>
              {p.openAlert && <Pill tone="critical">Open Critical Alert</Pill>}
              {!p.openAlert && <Pill tone={p.status.tone}>{p.status.label}</Pill>}
              {p.selfRegistered && <Pill tone="neutral">Signed up herself</Pill>}
            </div>
            <p className="text-body-md text-text-secondary">
              <span className="font-mono text-mono-md text-on-surface">{p.ref}</span>
              {p.age != null && ` • ${p.age} yrs`} • {p.programme}
            </p>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-5">
          <div>
            <div className={lbl}>Phone Number</div>
            <div className="font-mono text-mono-md text-on-surface">{p.phone}</div>
          </div>
          <div>
            <div className={lbl}>Preferred Language</div>
            <div className="text-body-md text-on-surface font-semibold">{p.language}</div>
          </div>
          <div>
            <div className={lbl}>Consent Status</div>
            <div className={`text-body-md font-semibold ${p.consent.includes("Recorded") ? "text-on-success-container" : "text-on-warning-container"}`}>{p.consent}</div>
          </div>
          {(canTalk || canCall) && (
            <div className="flex flex-wrap gap-2">
              {canTalk && <CallHerButton patientId={p.id} name={p.name} />}
              {canCall && <CallNowButton patientId={p.id} />}
            </div>
          )}
        </div>
      </section>

      <section className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
        <div className="lg:col-span-4 flex flex-col gap-gutter-md">
          <article className={card}>
            <h2 className="font-headline text-[17px] leading-6 text-on-surface border-b border-outline-variant pb-2">Personal &amp; Contact Information</h2>
            <dl className="grid grid-cols-1 gap-3">
              <div>
                <dt className={lbl}>Address &amp; Location</dt>
                <dd className="text-body-md text-on-surface">{p.address}</dd>
              </div>
              <div>
                <dt className={lbl}>Emergency Contact</dt>
                <dd className="text-body-md text-on-surface">
                  {p.emergencyContact.name}
                  {p.emergencyContact.relationship && ` (${p.emergencyContact.relationship})`} • <span className="font-mono text-mono-sm">{p.emergencyContact.phone}</span>
                </dd>
              </div>
              <div>
                <dt className={lbl}>Assigned Facility</dt>
                <dd className="text-body-md text-on-surface">{p.facility}</dd>
              </div>
              <div>
                <dt className={lbl}>Assigned Healthcare Worker</dt>
                <dd className="text-body-md text-on-surface">
                  {me.permissions.includes("patients:write") ? <AssignWorker patientId={p.id} patientName={p.name} current={p.assignedWorkerId ?? null} staff={staff} /> : p.assignedWorker}
                </dd>
              </div>
              <div>
                <dt className={lbl}>Next CareLine Call</dt>
                <dd className="text-body-md text-on-surface">{p.nextFollowUp}</dd>
              </div>
            </dl>
          </article>

          {me.permissions.includes("patients:write") && (
            <PhoneCheck patientId={p.id} phone={p.phone} checked={p.phoneChecked} />
          )}

          <article className={card}>
            <h2 className="font-headline text-[17px] leading-6 text-on-surface border-b border-outline-variant pb-2">Maternal &amp; Pregnancy Details</h2>
            {p.noPregnancy && me.permissions.includes("patients:write") ? <PregnancyMissing patientId={p.id} /> : <>
            <dl className="grid grid-cols-2 gap-3">
              <div>
                <dt className={lbl}>Last Menstrual Period</dt>
                <dd className="font-mono text-mono-md text-on-surface">{p.pregnancy.lmp}</dd>
              </div>
              <div>
                <dt className={lbl}>Est. Delivery Date (EDD)</dt>
                <dd className="font-mono text-mono-md text-primary">{p.pregnancy.edd}</dd>
              </div>
              <div>
                <dt className={lbl}>Gestational Age</dt>
                <dd className="text-body-md text-on-surface font-semibold">{p.pregnancy.gestationalAge}</dd>
              </div>
              <div>
                <dt className={lbl}>Parity</dt>
                <dd className="text-body-md text-on-surface">{p.pregnancy.parity}</dd>
              </div>
            </dl>
            <div className="pt-2 border-t border-outline-variant">
              <dt className={`${lbl} mb-1`}>Next Clinic Contact</dt>
              <dd className="text-body-sm text-on-surface">{p.pregnancy.notes}</dd>
            </div>
            </>}
          </article>
        </div>

        <div className="lg:col-span-8 flex flex-col gap-gutter-md">
        {p.report && <CaseReportCard report={p.report} title="Her Last Call With CareLine" openCall />}
        <article className={card}>
          <header className="flex flex-wrap items-center justify-between gap-2 border-b border-outline-variant pb-3">
            <div>
              <h2 className="font-headline text-[17px] leading-6 text-on-surface">Patient Activity Timeline</h2>
              <p className="text-body-sm text-text-secondary">Chronological record of voice calls, reported symptoms, alerts, and staff actions</p>
            </div>
            <span className="font-label text-label-sm px-2.5 py-1 rounded-full bg-soft-blush text-on-soft-blush">All Events ({p.timeline.length})</span>
          </header>
          {p.timeline.length === 0 && <p className="text-body-md text-text-secondary">No activity recorded yet. Schedule a follow-up to start monitoring.</p>}
          <ol className="flex flex-col gap-gutter-md">
            {p.timeline.map((e) => {
              const s = iconFor[e.kind];
              return (
                <li key={e.id} className="flex gap-3">
                  <div className={`w-8 h-8 rounded-full flex items-center justify-center shrink-0 mt-0.5 ${s.chip}`}>
                    <Icon name={s.icon} size={18} />
                  </div>
                  <div className={`flex-1 p-3.5 rounded-xl border flex flex-col gap-1.5 ${s.card}`}>
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className={`font-label text-label-lg ${e.kind === "alert" ? "text-on-critical-container" : "text-on-surface"}`}>{e.title}</span>
                      <span className="font-mono text-mono-sm text-text-secondary">{e.when}</span>
                    </div>
                    <p className={e.kind === "alert" ? "text-body-md text-on-surface" : "text-body-sm text-text-secondary"}>{e.body}</p>
                    {(e.alertId || e.callId) && (
                      <div className="pt-1 flex items-center gap-3">
                        {e.alertId && (
                          <Link href={`/alerts/${e.alertId}`} className="font-label text-label-md text-primary hover:underline">
                            Open Alert Details
                          </Link>
                        )}
                        {e.callId && (
                          <Link href={`/calls?call=${e.callId}`} className="font-label text-label-md text-text-secondary hover:underline">
                            View Call Transcript
                          </Link>
                        )}
                      </div>
                    )}
                  </div>
                </li>
              );
            })}
          </ol>
        </article>
        </div>
      </section>
    </>
  );
}
