import Link from "next/link";
import { Icon } from "@/components/ui/Icon";
import { button } from "@/components/ui/button";
import type { CaseReport } from "@/lib/types";

const LOOK: Record<CaseReport["level"], { box: string; badge: string; label: string; icon: string }> = {
  red: { box: "border-critical/40 bg-critical-container/50", badge: "bg-critical text-on-critical", label: "Critical", icon: "emergency" },
  amber: { box: "border-warning/40 bg-warning-container/50", badge: "bg-warning text-on-warning", label: "Call back today", icon: "warning" },
  undecided: { box: "border-warning/40 bg-warning-container/50", badge: "bg-warning text-on-warning", label: "Being asked more", icon: "hourglass_top" },
  green: { box: "border-outline-variant bg-success-container/40", badge: "bg-success-container text-on-success-container", label: "No danger sign", icon: "check_circle" },
  none: { box: "border-outline-variant bg-surface-subtle", badge: "bg-surface-subtle text-on-surface border border-outline-variant", label: "Not checked", icon: "info" },
};

const h3 = "font-label text-label-lg text-on-surface";
const box = "p-3 rounded-xl bg-surface-subtle border border-outline-variant flex flex-col gap-1";

/** Everything CareLine found out about her on a call, what it did, and what the nurse does next. */
export function CaseReportCard({ report: r, title = "What CareLine Found Out", badge, openCall = false }: { report: CaseReport; title?: string; badge?: string; openCall?: boolean }) {
  const look = LOOK[r.level];
  return (
    <article className="cl-card p-5 flex flex-col gap-5" aria-label={title}>
      <header className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="font-headline text-[17px] leading-6 text-on-surface">{title}</h2>
        <span className="text-body-sm text-text-secondary">{r.when}</span>
      </header>

      <div className={`p-4 rounded-xl border flex flex-col gap-2 ${look.box}`}>
        <span className={`self-start inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-label-sm font-label ${look.badge}`}>
          <Icon name={look.icon} size={14} /> {badge ?? look.label}
        </span>
        <p className="font-headline text-headline-md text-on-surface">{r.title}</p>
        {r.why.map((w) => (
          <p key={w} className="text-body-md text-on-surface">Why it matters: {w}.</p>
        ))}
        {r.summary && <p className="text-body-md text-on-surface">{r.summary}</p>}
      </div>

      {r.toDo.length > 0 && <ToDo steps={r.toDo} />}

      {r.said.length > 0 && (
        <section className="flex flex-col gap-2">
          <h3 className={h3}>What She Told CareLine</h3>
          <ul className="flex flex-col gap-2">
            {r.said.map((s) => (
              <li key={s.sign + s.words} className={box}>
                <span className="font-label text-label-md text-on-surface">{s.sign}</span>
                {s.words && <span className="text-body-md text-on-surface">“{s.words}”</span>}
                {s.details.length > 0 && <span className="text-body-sm text-text-secondary">{s.details.join(" • ")}</span>}
              </li>
            ))}
          </ul>
        </section>
      )}
      {r.denied.length > 0 && (
        <p className="text-body-md text-on-surface">
          <span className="font-label text-label-md">She does not have:</span> {r.denied.join(", ").toLowerCase()}.
        </p>
      )}
      {r.notAsked.length > 0 && (
        <p className="text-body-md text-on-surface">
          <span className="font-label text-label-md">Not asked on this call:</span> {r.notAsked.join(", ")}.
        </p>
      )}

      {(r.location || r.goesTo) && (
        <section className="flex flex-col gap-1">
          <h3 className={h3}>Where She Is</h3>
          {r.location && <p className="text-body-md text-on-surface">She said she is at: {r.location}</p>}
          {r.goesTo && (
            <p className="text-body-md text-on-surface">
              She was told to come to {r.goesTo.here ? "you" : <strong>{r.goesTo.name}</strong>}
              {!r.goesTo.here && r.goesTo.phone && ` (${r.goesTo.phone})`}.
            </p>
          )}
        </section>
      )}

      {r.family.length > 0 && (
        <section className="flex flex-col gap-2">
          <h3 className={h3}>Her Family</h3>
          {r.family.map((f) => (
            <div key={f.callId} className={box}>
              <Link href={`/calls?call=${f.callId}`} className="font-label text-label-md text-primary hover:underline">
                {f.title}
              </Link>
              {f.summary && <p className="text-body-md text-on-surface">{f.summary}</p>}
              {f.words.length > 0 && <p className="text-body-sm text-text-secondary">They said: “{f.words.join("” “")}”</p>}
            </div>
          ))}
        </section>
      )}

      {r.done.length > 0 && (
        <section className="flex flex-col gap-2">
          <h3 className={h3}>What CareLine Did</h3>
          <ol className="flex flex-col gap-2">
            {r.done.map((d, i) => (
              <li key={i} className="flex gap-3">
                <span className="font-mono text-mono-sm text-text-secondary shrink-0 w-12 pt-0.5">{d.time}</span>
                <span className="text-body-md text-on-surface">{d.text}</span>
              </li>
            ))}
          </ol>
        </section>
      )}

      <footer className="pt-3 border-t border-outline-variant flex flex-wrap items-center justify-between gap-2">
        <span className="text-body-sm text-text-secondary">
          {r.ruleIds.length > 0 ? `Decided by the safety rules, not by the AI: ${r.rules.join(" ")}` : "CareLine supports clinical review; it does not diagnose."}
        </span>
        <span className="flex flex-wrap gap-2">
          {openCall && (
            <Link href={`/calls?call=${r.callId}`} className={button.secondary}>
              Open Full Call
            </Link>
          )}
          {r.alertId && (
            <Link href={`/alerts/${r.alertId}`} className={r.alertOpen ? button.primary : button.secondary}>
              Open Clinical Alert
            </Link>
          )}
        </span>
      </footer>
    </article>
  );
}

export function ToDo({ steps }: { steps: string[] }) {
  return (
    <section className="p-4 rounded-xl border border-primary/30 bg-soft-blush/50 flex flex-col gap-2">
      <h3 className={h3}>What To Do Now</h3>
      <ol className="list-decimal pl-5 flex flex-col gap-1.5">
        {steps.map((s) => (
          <li key={s} className="text-body-md text-on-surface">{s}</li>
        ))}
      </ol>
    </section>
  );
}
