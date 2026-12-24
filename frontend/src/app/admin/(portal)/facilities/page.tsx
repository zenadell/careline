import Link from "next/link";
import { Suspense } from "react";
import { FacilityActions } from "@/components/admin/FacilityActions";
import { FacilityVoice } from "@/components/admin/FacilityVoice";
import { Icon } from "@/components/ui/Icon";
import { PageHeader } from "@/components/ui/PageHeader";
import { Pill } from "@/components/ui/Pill";
import { facilityTypeLabel, getAdminStats, listFacilities, type FacilityStatus } from "@/lib/api/admin";
import { fmtDate } from "@/lib/api/map";
import type { Tone } from "@/lib/types";

export const instant = false;
export const metadata = { title: "Facilities — CareLine Admin" };

const TABS: { key: FacilityStatus | "all"; label: string }[] = [
  { key: "all", label: "All" },
  { key: "pending", label: "Pending" },
  { key: "approved", label: "Approved" },
  { key: "suspended", label: "Suspended" },
  { key: "rejected", label: "Rejected" },
];
const TONE: Record<FacilityStatus, Tone> = { pending: "warning", approved: "success", suspended: "critical", rejected: "neutral" };

async function Facilities({ searchParams }: { searchParams: PageProps<"/admin/facilities">["searchParams"] }) {
  const sp = await searchParams;
  const raw = typeof sp.status === "string" ? sp.status : "all";
  const status = (TABS.some((t) => t.key === raw) ? raw : "all") as FacilityStatus | "all";
  const [rows, stats] = await Promise.all([listFacilities(status === "all" ? undefined : status), getAdminStats()]);
  const count = (k: FacilityStatus | "all") => (k === "all" ? Object.values(stats.hospitals).reduce((a, b) => a + (b ?? 0), 0) : (stats.hospitals[k] ?? 0));

  return (
    <>
      <nav aria-label="Filter by status" className="flex flex-wrap gap-2">
        {TABS.map((t) => {
          const on = t.key === status;
          return (
            <Link
              key={t.key}
              href={t.key === "all" ? "/admin/facilities" : `/admin/facilities?status=${t.key}`}
              aria-current={on ? "page" : undefined}
              className={`inline-flex items-center gap-2 rounded-full px-4 py-2 font-label text-label-md transition-all ${
                on ? "bg-primary text-on-primary shadow-[0_10px_24px_-12px_var(--color-glow)]" : "bg-surface-card border border-outline-variant text-on-surface hover:bg-soft-blush"
              }`}
            >
              {t.label}
              <span className={`min-w-5 rounded-full px-1.5 text-[11px] leading-5 text-center ${on ? "bg-white/20" : "bg-surface-subtle text-text-secondary"}`}>{count(t.key)}</span>
            </Link>
          );
        })}
      </nav>

      <section className="cl-card overflow-hidden cl-fade-up">
        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse min-w-[860px]">
            <thead>
              <tr className="border-b border-outline-variant/70">
                {["Facility", "Location", "Contact", "Patients", "Open alerts", "Calls", "Status", "Voice and access"].map((h) => (
                  <th key={h} scope="col" className="px-2.5 first:pl-5 last:pr-5 py-3 font-label text-label-sm uppercase tracking-wide text-text-secondary">
                    {h}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-outline-variant/60">
              {rows.map((f) => (
                <tr key={f.id} className="hover:bg-canvas-raised transition-colors">
                  <td className="px-2.5 first:pl-5 last:pr-5 py-3.5">
                    <span className="flex items-center gap-3">
                      <span className="cl-icon-tile !hidden 2xl:!flex shrink-0 !w-10 !h-10 !rounded-xl text-primary bg-soft-blush/60">
                        <Icon name="local_hospital" size={20} />
                      </span>
                      <span>
                        <span className="block font-label text-label-lg text-on-surface">{f.name}</span>
                        <span className="block text-body-sm text-text-secondary">
                          {facilityTypeLabel(f.facility_type)} · since {fmtDate((f.approved_at ?? f.created_at).slice(0, 10))}
                        </span>
                      </span>
                    </span>
                  </td>
                  <td className="px-2.5 first:pl-5 last:pr-5 py-3.5 text-body-sm text-on-surface">
                    {[f.lga, f.state].filter(Boolean).join(", ")}
                    <span className="block text-text-secondary truncate max-w-[9rem] 2xl:max-w-[14rem]">{f.address}</span>
                  </td>
                  <td className="px-2.5 first:pl-5 last:pr-5 py-3.5 text-body-sm">
                    <span className="block text-on-surface">{f.phone}</span>
                    <span className="block text-text-secondary">{f.email}</span>
                  </td>
                  <td className="px-2.5 first:pl-5 last:pr-5 py-3.5 font-mono text-mono-sm tabular-nums">{f.patients}</td>
                  <td className="px-2.5 first:pl-5 last:pr-5 py-3.5 font-mono text-mono-sm tabular-nums">
                    <span className={f.open_alerts ? "text-critical font-semibold" : ""}>{f.open_alerts}</span>
                  </td>
                  <td className="px-2.5 first:pl-5 last:pr-5 py-3.5 font-mono text-mono-sm tabular-nums">{f.calls}</td>
                  <td className="px-2.5 first:pl-5 last:pr-5 py-3.5">
                    <Pill tone={TONE[f.status]}>{f.status.charAt(0).toUpperCase() + f.status.slice(1)}</Pill>
                  </td>
                  <td className="px-2.5 first:pl-5 last:pr-5 py-3.5">
                    <div className="flex flex-col items-start gap-1.5">
                      {f.status !== "rejected" && <FacilityVoice key={f.voice} id={f.id} name={f.name} voice={f.voice} />}
                      <FacilityActions id={f.id} name={f.name} status={f.status} />
                    </div>
                  </td>
                </tr>
              ))}
              {rows.length === 0 && (
                <tr>
                  <td colSpan={8} className="px-5 py-10 text-center text-body-md text-text-secondary">
                    No {status === "all" ? "" : status} facilities.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </section>
    </>
  );
}

export default function FacilitiesPage({ searchParams }: PageProps<"/admin/facilities">) {
  return (
    <>
      <PageHeader title="Facilities" description="Approve new sign-ups, choose each facility's calling voice, suspend or reinstate facilities" />
      <Suspense fallback={<div className="h-96 cl-card animate-pulse" />}>
        <Facilities searchParams={searchParams} />
      </Suspense>
    </>
  );
}
