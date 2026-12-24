"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { CaseReportCard } from "@/components/hospital/CaseReportCard";
import { Icon } from "@/components/ui/Icon";
import { PageHeader } from "@/components/ui/PageHeader";
import { Pill, toneText } from "@/components/ui/Pill";
import type { CallRecord } from "@/lib/types";

/** `chosen`: a call was opened by hand. Then its report comes first and the list after it. */
export function CallHistory({ calls, opened, openId, chosen = false, page = 1, pager, whoAnswers }: { whoAnswers?: React.ReactNode; calls: CallRecord[]; opened: CallRecord | null; openId?: string; chosen?: boolean; page?: number; pager?: React.ReactNode }) {
  const router = useRouter();
  const [selectedId, setSelectedId] = useState(openId);
  // Follow the URL when it changes without a click here (Back button, a link to another call).
  const [lastOpenId, setLastOpenId] = useState(openId);
  if (openId !== lastOpenId) {
    setLastOpenId(openId);
    setSelectedId(openId);
  }
  // The opened call can be on another page. Never show a different call in its place.
  const call = calls.find((c) => c.id === selectedId) ?? (opened?.id === selectedId ? opened : null);
  // Keep the page current while a call is ringing or going on. (Old unanswered calls do not keep it refreshing.)
  const live = Boolean(call?.live);
  useEffect(() => {
    if (!live) return;
    const t = setInterval(() => router.refresh(), 4000);
    return () => clearInterval(t);
  }, [live, router]);
  // Selecting a call re-renders the page on the server with that call's transcript.
  const select = (id: string) => {
    setSelectedId(id);
    router.push(`/calls?call=${id}${page > 1 ? `&page=${page}` : ""}`);
  };

  const list = (
    <section className="cl-card overflow-hidden">
      <div className="overflow-x-auto">
        <table className="w-full text-left border-collapse">
          <thead className="bg-surface-subtle border-b border-outline-variant">
            <tr>
              {["Patient", "Direction", "Date & Time", "Duration", "Call Purpose", "Outcome", "Follow-up Status"].map((h) => (
                <th key={h} scope="col" className="px-gutter-md py-3 font-label text-label-md text-on-surface">
                  {h}
                </th>
              ))}
            </tr>
          </thead>
          <tbody className="divide-y divide-outline-variant">
            {calls.map((c) => {
              const active = c.id === call?.id;
              return (
                <tr key={c.id} className={active ? "bg-soft-blush/50" : "hover:bg-surface"}>
                  <td className="px-gutter-md py-3">
                    <button type="button" onClick={() => select(c.id)} aria-pressed={active} className={`font-label text-label-lg hover:underline text-left ${active ? "text-primary" : "text-on-surface"}`}>
                      {c.patientName}
                    </button>
                  </td>
                  <td className="px-gutter-md py-3">
                    <span className="inline-flex items-center gap-1 text-body-sm text-on-surface">
                      <Icon name={c.direction === "Outbound" ? "call_made" : "call_received"} size={16} className={c.direction === "Outbound" ? "text-primary" : "text-berry-accent"} />
                      {c.direction}
                    </span>
                  </td>
                  <td className="px-gutter-md py-3 font-mono text-mono-sm text-on-surface whitespace-nowrap">{c.when}</td>
                  <td className="px-gutter-md py-3 font-mono text-mono-sm text-on-surface">{c.duration}</td>
                  <td className="px-gutter-md py-3 text-body-sm text-on-surface">{c.purpose}</td>
                  <td className="px-gutter-md py-3 whitespace-nowrap">
                    <Pill tone={c.outcome.tone}>{c.outcome.label}</Pill>
                  </td>
                  <td className={`px-gutter-md py-3 text-body-sm ${c.followUpStatus.tone === "neutral" ? "text-text-secondary" : `font-semibold ${toneText[c.followUpStatus.tone]}`}`}>{c.followUpStatus.label}</td>
                </tr>
              );
            })}
            {calls.length === 0 && (
              <tr>
                <td colSpan={7} className="px-gutter-md py-section text-center text-body-md text-text-secondary">
                  No calls yet. Calls appear here as soon as CareLine dials a patient or a patient calls in.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
      {pager}
    </section>
  );
  const details = (
    <>
      {selectedId && !call && (
        <p role="status" className="p-5 cl-card text-body-md text-text-secondary text-center">
          This call was not found. Choose another one from the list.
        </p>
      )}

      {call && !call.detailLoaded && !call.live && (
        <p role="status" className="p-5 cl-card text-body-md text-text-secondary text-center">
          Loading the conversation…
        </p>
      )}

      {call && call.detailLoaded && !call.live && (
        <section className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start" aria-label={`Call with ${call.patientName}`}>
          <div className="lg:col-span-7 flex flex-col gap-5">
            {call.report && <CaseReportCard report={call.report} badge={call.nurse && "Nurse call"} title={call.nurse ? "What the Nurse Wrote Down" : call.report.callId === call.id ? undefined : `Why ${call.patientName.split(" ")[0]}’s Family Was Called`} openCall={call.report.callId !== call.id} />}
          </div>

          <article className="lg:col-span-5 cl-card p-5 flex flex-col gap-gutter-md">
            <header className="flex items-center justify-between border-b border-outline-variant pb-3 gap-2">
              <div>
                <h2 className="font-headline text-[17px] leading-6 text-on-surface">Conversation Transcript</h2>
                <p className="text-body-sm text-text-secondary">
                  {call.patientName} • {call.when} • {call.channel}
                </p>
              </div>
              <span className="font-mono text-mono-sm px-2 py-1 rounded-full bg-surface-subtle text-on-surface">{call.duration}</span>
            </header>
            <div className="flex flex-col gap-3">
              {call.transcript.length === 0 && <p className="text-body-md text-text-secondary">{call.nurse ? "Calls between a nurse and a patient are not recorded." : "No transcript was recorded for this call."}</p>}
              {call.transcript.map((l, i) => l.speaker === "system" ? (
                <p key={i} className="flex gap-2 px-3 text-body-sm text-text-secondary">
                  <Icon name="rule" size={16} className="mt-0.5 shrink-0 text-primary" />
                  <span>
                    <span className="font-mono text-mono-sm">{l.time}</span> • {l.text}
                  </span>
                </p>
              ) : (
                <div key={i} className={`p-3 rounded-xl ${l.flagged ? "bg-critical-container/50 border border-critical/30" : l.speaker === "patient" ? "bg-soft-blush/50 border border-outline-variant" : "bg-surface-subtle"}`}>
                  <div className={`font-label text-label-sm mb-1 ${l.flagged ? "text-on-critical-container" : l.speaker === "patient" ? "text-dark-wine" : "text-primary"}`}>
                    {l.label} • {l.time}
                  </div>
                  <p className="text-body-md text-on-surface">“{l.text}”</p>
                </div>
              ))}
            </div>
          </article>

        </section>
      )}
    </>
  );

  return (
    <>
      <PageHeader title="Calls & Conversation History" description="Review inbound & outbound voice interactions, AI-extracted symptoms, and clinician rule evaluations" actions={whoAnswers} />

      {call?.live && (
        <section role="status" className="cl-card p-5 flex items-center gap-gutter-md">
          <span className="relative w-12 h-12 shrink-0">
            <span aria-hidden="true" className="absolute inset-0 rounded-full bg-primary/40 cl-pulse-ring" />
            <span className="relative w-12 h-12 rounded-full bg-primary text-on-primary flex items-center justify-center">
              <Icon name="phone_forwarded" size={22} />
            </span>
          </span>
          <div>
            <h2 className="font-headline text-[17px] leading-6 text-on-surface">{call.live.title}</h2>
            <p className="text-body-md text-text-secondary">{call.live.text}</p>
          </div>
        </section>
      )}

      {chosen ? details : list}
      {chosen ? list : details}
    </>
  );
}
