"use client";

import { useState } from "react";
import { PageHeader } from "@/components/ui/PageHeader";
import { field } from "@/components/ui/button";
import type { ReportsData } from "@/lib/types";

const barColor = { primary: "bg-primary", "secondary-berry": "bg-secondary-berry", "berry-accent": "bg-berry-accent", warning: "bg-warning" } as const;
const OPTIONS = [
  { key: "30d", label: "Last 30 Days" },
  { key: "7d", label: "Last 7 Days" },
  { key: "qtd", label: "Last 90 Days" },
];

export function ReportsView({ reports }: { reports: Record<string, ReportsData> }) {
  const [range, setRange] = useState("30d");
  const r = reports[range];
  const card = "bg-surface-card border border-outline-variant rounded-md";

  return (
    <>
      <PageHeader
        title="Reports & Analytics"
        description="Call completion, alert triage and facility activity, worked out from your facility's calls, follow-ups and alerts"
        actions={
          <select aria-label="Date range" value={range} onChange={(e) => setRange(e.target.value)} className={`${field} w-auto bg-surface-card`}>
            {OPTIONS.map((o) => (
              <option key={o.key} value={o.key}>
                {o.label}
              </option>
            ))}
          </select>
        }
      />

      <section aria-label="Key metrics" className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-gutter-md">
        {[
          { label: "Call Completion Rate", m: r.completionRate, v: "text-primary", d: "text-on-success-container" },
          { label: "Patient Response Rate", m: r.responseRate, v: "text-on-surface", d: "text-text-secondary" },
          { label: "Missed Follow-ups", m: r.missedFollowUps, v: "text-on-warning-container", d: "text-text-secondary" },
          { label: "Median Alert Resolution", m: r.medianResolution, v: "text-on-surface", d: "text-text-secondary" },
        ].map(({ label, m, v, d }) => (
          <article key={label} className={`${card} p-gutter-md flex flex-col gap-1`}>
            <span className="font-label text-label-md text-text-secondary">{label}</span>
            <div className={`font-headline text-display-lg tabular-nums ${v}`}>{m.value}</div>
            <span className={`text-body-sm ${d}`}>{m.detail}</span>
          </article>
        ))}
      </section>
      <p className="text-body-sm text-text-secondary -mt-gutter-sm">A higher alert count is not by itself evidence of better or worse care; interpret alongside clinician review outcomes.</p>

      <section className="grid grid-cols-1 lg:grid-cols-12 gap-gutter-lg items-stretch">
        <article className={`lg:col-span-6 ${card} p-gutter-lg flex flex-col gap-gutter-md`}>
          <header>
            <h2 className="font-headline text-headline-md text-on-surface">Alert Categories ({r.range})</h2>
            <p className="text-body-sm text-text-secondary">Breakdown of clinician-approved rules triggered</p>
          </header>
          <ul className="flex flex-col gap-3.5">
            {r.alertCategories.length === 0 && <li className="text-body-md text-text-secondary">No alerts in this period.</li>}
            {r.alertCategories.map((c) => (
              <li key={c.label} className="flex flex-col gap-1">
                <div className="flex justify-between gap-2 text-body-sm">
                  <span className="font-semibold text-on-surface">{c.label}</span>
                  <span className="font-mono tabular-nums whitespace-nowrap">
                    {c.count} ({c.percent}%)
                  </span>
                </div>
                <div className="w-full h-3 rounded-full bg-surface-subtle overflow-hidden" role="presentation">
                  <div className={`h-full rounded-full ${barColor[c.color]}`} style={{ width: `${c.percent}%` }} />
                </div>
              </li>
            ))}
          </ul>
        </article>

        <article className={`lg:col-span-6 ${card} overflow-hidden flex flex-col`}>
          <header className="px-gutter-lg py-gutter-md border-b border-outline-variant">
            <h2 className="font-headline text-headline-md text-on-surface">Facility-Level Activity</h2>
            <p className="text-body-sm text-text-secondary">Voice follow-up volume and resolution speed</p>
          </header>
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse">
              <thead className="bg-surface-subtle border-b border-outline-variant">
                <tr>
                  {["Facility", "Calls", "Response", "Avg. Resolve"].map((h) => (
                    <th key={h} scope="col" className="px-gutter-md py-2.5 font-label text-label-md text-on-surface">
                      {h}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody className="divide-y divide-outline-variant">
                {r.facilities.map((f) => (
                  <tr key={f.name}>
                    <td className="px-gutter-md py-3 font-semibold text-body-md text-on-surface">{f.name}</td>
                    <td className="px-gutter-md py-3 font-mono text-mono-sm tabular-nums">{f.calls.toLocaleString("en-NG")}</td>
                    <td className="px-gutter-md py-3 font-mono text-mono-sm tabular-nums">{f.response}</td>
                    <td className="px-gutter-md py-3 font-mono text-mono-sm tabular-nums">{f.avgResolve}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </article>
      </section>
    </>
  );
}
