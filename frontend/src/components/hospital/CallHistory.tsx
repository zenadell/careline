"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { Icon } from "@/components/ui/Icon";
import { PageHeader } from "@/components/ui/PageHeader";
import { Pill, toneText } from "@/components/ui/Pill";
import { button } from "@/components/ui/button";
import type { CallRecord } from "@/lib/types";

export function CallHistory({ calls, opened, openId, page = 1, pager }: { calls: CallRecord[]; opened: CallRecord | null; openId?: string; page?: number; pager?: React.ReactNode }) {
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
  // Selecting a call re-renders the page on the server with that call's transcript.
  const select = (id: string) => {
    setSelectedId(id);
    router.push(`/calls?call=${id}${page > 1 ? `&page=${page}` : ""}`, { scroll: false });
  };

  return (
    <>
      <PageHeader title="Calls & Conversation History" description="Review inbound & outbound voice interactions, AI-extracted symptoms, and clinician rule evaluations" />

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

      {selectedId && !call && (
        <p role="status" className="p-5 cl-card text-body-md text-text-secondary text-center">
          This call was not found. Choose a call from the list above.
        </p>
      )}

      {call && !call.detailLoaded && (
        <p role="status" className="p-5 cl-card text-body-md text-text-secondary text-center">
          Loading the conversation…
        </p>
      )}

      {call && call.detailLoaded && (
        <section className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start" aria-label={`Call with ${call.patientName}`}>
          <article className="lg:col-span-6 cl-card p-5 flex flex-col gap-gutter-md">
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
              {call.transcript.length === 0 && <p className="text-body-md text-text-secondary">No transcript was recorded for this call.</p>}
              {call.transcript.map((l, i) => (
                <div key={i} className={`p-3 rounded-xl ${l.flagged ? "bg-critical-container/50 border border-critical/30" : l.speaker === "patient" ? "bg-soft-blush/50 border border-outline-variant" : "bg-surface-subtle"}`}>
                  <div className={`font-label text-label-sm mb-1 ${l.flagged ? "text-on-critical-container" : l.speaker === "patient" ? "text-dark-wine" : "text-primary"}`}>
                    {l.label} • {l.time}
                  </div>
                  <p className="text-body-md text-on-surface">“{l.text}”</p>
                </div>
              ))}
            </div>
          </article>

          <article className="lg:col-span-6 cl-card p-5 flex flex-col gap-gutter-md">
            <header className="flex items-center justify-between border-b border-outline-variant pb-3 gap-2">
              <div>
                <h2 className="font-headline text-[17px] leading-6 text-on-surface">Structured Clinical Review</h2>
                <p className="text-body-sm text-text-secondary">AI-extracted findings for clinician-approved rule evaluation</p>
              </div>
              <span className="px-2.5 py-1 rounded-full bg-soft-blush text-on-soft-blush font-mono text-mono-sm whitespace-nowrap">Confidence: {call.confidence}%</span>
            </header>
            <div className="flex flex-col gap-gutter-md">
              <div>
                <div className="font-label text-label-md text-text-secondary mb-1">AI-Generated Summary</div>
                <p className="text-body-md text-on-surface">{call.summary}</p>
              </div>
              <div>
                <div className="font-label text-label-md text-text-secondary mb-1.5">Extracted Symptoms &amp; Patient Responses</div>
                <div className="flex flex-wrap gap-2">
                  {call.symptoms.length === 0 && <span className="text-body-sm text-text-secondary">None recorded.</span>}
                  {call.symptoms.map((s) => (
                    <Pill key={s.label} tone={s.tone} dot={false} className="px-2.5 py-1">
                      {s.label}
                    </Pill>
                  ))}
                </div>
              </div>
              {call.rule ? (
                <div className="p-3.5 rounded-xl border border-critical/30 bg-critical-container/40 flex flex-col gap-1">
                  <div className="font-label text-label-md text-on-critical-container">Clinical Rule Result: {call.rule.code} Triggered</div>
                  <p className="text-body-sm text-on-surface">{call.rule.text}</p>
                </div>
              ) : (
                <div className="p-3.5 rounded-xl border border-outline-variant bg-surface-subtle">
                  <div className="font-label text-label-md text-on-surface">Clinical Rule Result: No rule triggered</div>
                  <p className="text-body-sm text-text-secondary">
                    {call.completed ? "No danger sign reported on this call. Keep following her usual care plan." : "This call was not completed, so her symptoms were not fully checked."}
                  </p>
                </div>
              )}
              <div>
                <div className="font-label text-label-md text-text-secondary mb-1">Recommended Next Step</div>
                <p className="text-body-md text-on-surface font-semibold">{call.nextStep}</p>
              </div>
              <div className="pt-3 border-t border-outline-variant flex flex-wrap items-center justify-between gap-2">
                <span className="text-body-sm text-text-secondary">Staff Review: {call.staffReview}</span>
                {call.alertId && (
                  <Link href={`/alerts/${call.alertId}`} className={button.primary}>
                    Open Clinical Alert
                  </Link>
                )}
              </div>
            </div>
          </article>
        </section>
      )}
    </>
  );
}
