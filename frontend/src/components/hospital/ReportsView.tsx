"use client";

import { useState } from "react";
import { motion } from "motion/react";
import { Segmented } from "@/components/dashboard/widgets";
import { Icon } from "@/components/ui/Icon";
import { PageHeader } from "@/components/ui/PageHeader";
import type { ReportsData } from "@/lib/types";

const barColor = { primary: "bg-primary", "secondary-berry": "bg-secondary-berry", "berry-accent": "bg-berry-accent", warning: "bg-warning" } as const;
const OPTIONS = [
  { value: "7d", label: "7 days" },
  { value: "30d", label: "30 days" },
  { value: "qtd", label: "90 days" },
];

export function ReportsView({ reports }: { reports: Record<string, ReportsData> }) {
  const [range, setRange] = useState("30d");
  const r = reports[range];
  const card = "cl-card";

  return (
    <>
      <PageHeader
        title="Reports & Analytics"
        description="Call completion, alert triage and facility activity, worked out from your facility's calls, follow-ups and alerts"
        actions={
<Segmented label="Date range" value={range} onChange={setRange} options={OPTIONS} />
        }
      />

      <section aria-label="Key metrics" className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-5">
        {[
          { label: "Call completion", icon: "task_alt", m: r.completionRate },
          { label: "Patient response", icon: "record_voice_over", m: r.responseRate },
          { label: "Missed follow-ups", icon: "phone_missed", m: r.missedFollowUps },
          { label: "Median alert resolution", icon: "timer", m: r.medianResolution },
        ].map(({ label, icon, m }, i) => (
          <motion.article
            key={label}
            initial={{ opacity: 0, y: 14 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.5, delay: i * 0.05, ease: [0.2, 0, 0, 1] }}
            className={`${i === 0 ? "cl-card cl-card-hero" : card} p-5 flex flex-col gap-3`}
          >
            <span className={`cl-icon-tile ${i === 0 ? "!border-white/25 bg-white/10 text-white" : "text-primary bg-soft-blush/60"}`}>
              <Icon name={icon} size={22} />
            </span>
            <span className={`font-label text-label-md ${i === 0 ? "text-white/80" : "text-text-secondary"}`}>{label}</span>
            <motion.div key={range + m.value} initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }} className="font-headline text-[30px] leading-9 tabular-nums">
              {m.value}
            </motion.div>
            <span className={`text-body-sm ${i === 0 ? "text-white/75" : "text-text-secondary"}`}>{m.detail}</span>
          </motion.article>
        ))}
      </section>
      <p className="text-body-sm text-text-secondary -mt-gutter-sm">A higher alert count is not by itself evidence of better or worse care; interpret alongside clinician review outcomes.</p>

      <section className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-stretch">
        <article className={`lg:col-span-6 ${card} p-5 flex flex-col gap-gutter-md`}>
          <header>
            <h2 className="font-headline text-[17px] leading-6 text-on-surface">Alert Categories ({r.range})</h2>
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
                  <motion.div className={`h-full rounded-full ${barColor[c.color]}`} initial={{ width: 0 }} animate={{ width: `${c.percent}%` }} transition={{ duration: 0.8, ease: [0.2, 0, 0, 1] }} />
                </div>
              </li>
            ))}
          </ul>
        </article>

        <article className={`lg:col-span-6 ${card} overflow-hidden flex flex-col`}>
          <header className="px-gutter-lg py-gutter-md border-b border-outline-variant">
            <h2 className="font-headline text-[17px] leading-6 text-on-surface">Facility-Level Activity</h2>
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
