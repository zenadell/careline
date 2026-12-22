import { VerifyChain } from "@/components/admin/VerifyChain";
import { Card, CardHeader } from "@/components/dashboard/widgets";
import { Icon } from "@/components/ui/Icon";
import { PageHeader } from "@/components/ui/PageHeader";
import { listAdminUsers, listAudit, listFacilities } from "@/lib/api/admin";
import { fmtDateTime, humanize } from "@/lib/api/map";

export const instant = false;
export const metadata = { title: "Audit log — CareLine Admin" };

const ICON: Record<string, string> = { auth: "key", admin: "shield_person", patient: "person", alert: "e911_emergency", call: "call", follow_up: "schedule", staff: "badge", hospital: "domain" };

export default async function AuditPage() {
  const [entries, users, facilities] = await Promise.all([listAudit(200), listAdminUsers(), listFacilities()]);
  const who = new Map(users.map((u) => [u.id, u.full_name]));
  const where = new Map(facilities.map((f) => [f.id, f.name]));
  const actors = new Set(entries.map((e) => e.actor_id).filter(Boolean)).size;
  const sensitive = entries.filter((e) => /disable|suspend|reject|unlock|mfa|password/.test(e.action)).length;

  return (
    <>
      <PageHeader title="Audit log" description="Who did what, when — newest first (latest 200 entries)" />
      <div className="grid grid-cols-1 xl:grid-cols-12 gap-5 items-start">
        <section className="xl:col-span-8 cl-card overflow-hidden cl-fade-up">
          <ul className="divide-y divide-outline-variant/60">
            {entries.map((e) => {
              const area = e.action.split(".")[0];
              const detail = e.details && Object.keys(e.details).length ? Object.entries(e.details).map(([k, v]) => `${humanize(k)}: ${typeof v === "object" ? JSON.stringify(v) : String(v)}`).join(" · ") : "";
              return (
                <li key={e.id} className="flex items-start gap-3 px-5 py-3 hover:bg-canvas-raised transition-colors">
                  <span className="mt-0.5 w-9 h-9 rounded-xl bg-soft-blush/70 text-primary flex items-center justify-center shrink-0">
                    <Icon name={ICON[area] ?? "history"} size={18} />
                  </span>
                  <span className="flex-1 min-w-0">
                    <span className="flex flex-wrap items-baseline gap-x-2">
                      <span className="font-label text-label-lg text-on-surface">{humanize(e.action.replace(/\./g, " · ").replace(/_/g, " "))}</span>
                      <span className="text-body-sm text-text-secondary">
                        by {e.actor_id ? (who.get(e.actor_id) ?? `${humanize(e.actor_type)} ${e.actor_id.slice(0, 8)}`) : humanize(e.actor_type)}
                        {e.hospital_id && where.get(e.hospital_id) ? ` · ${where.get(e.hospital_id)}` : ""}
                      </span>
                    </span>
                    {detail && <span className="block text-body-sm text-text-secondary truncate">{detail}</span>}
                  </span>
                  <span className="text-right shrink-0">
                    <span className="block text-body-sm text-on-surface whitespace-nowrap">{fmtDateTime(e.at)}</span>
                    <span className="block font-mono text-[11px] text-text-secondary">
                      #{e.id}
                      {e.ip ? ` · ${e.ip}` : ""}
                    </span>
                  </span>
                </li>
              );
            })}
            {entries.length === 0 && <li className="p-8 text-center text-text-secondary">No entries yet.</li>}
          </ul>
        </section>

        <div className="xl:col-span-4 flex flex-col gap-5 xl:sticky xl:top-5">
          <section className="cl-card cl-card-hero p-6 flex flex-col gap-3 cl-fade-up">
            <span className="cl-icon-tile !border-white/25 bg-white/10 text-white">
              <Icon name="link" size={22} />
            </span>
            <h2 className="font-headline text-[19px] leading-6">Tamper-proof chain</h2>
            <VerifyChain />
          </section>
          <Card delay={0.1} className="flex flex-col gap-3">
            <CardHeader title="In this view" />
            {[
              { label: "Entries", value: entries.length, icon: "list" },
              { label: "Different people & services", value: actors, icon: "group" },
              { label: "Security-sensitive actions", value: sensitive, icon: "policy" },
            ].map((r) => (
              <div key={r.label} className="flex items-center gap-3">
                <span className="w-9 h-9 rounded-xl bg-surface-subtle text-primary flex items-center justify-center">
                  <Icon name={r.icon} size={18} />
                </span>
                <span className="flex-1 text-body-md text-on-surface">{r.label}</span>
                <span className="font-headline text-[20px] tabular-nums">{r.value}</span>
              </div>
            ))}
          </Card>
        </div>
      </div>
    </>
  );
}
