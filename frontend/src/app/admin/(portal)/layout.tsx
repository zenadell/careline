import { connection } from "next/server";
import { Suspense } from "react";
import { AppShell } from "@/components/dashboard/AppShell";
import { ShellFallback } from "@/components/dashboard/ShellFallback";
import { getAdminMe, getAdminStats } from "@/lib/api/admin";
import { greetingLagos, initials, longDateLagos } from "@/lib/api/map";

/** Signed-in admin's own view, so it waits for the backend (no static shell). */
export const instant = false;

async function Shell({ children }: { children: React.ReactNode }) {
  await connection(); // the greeting and date depend on the time of the request
  const [me, stats] = await Promise.all([getAdminMe(), getAdminStats()]);
  return (
    <AppShell
      portal="admin"
      user={{ name: me.full_name, initials: initials(me.full_name), role: "Platform admin" }}
      greeting={greetingLagos()}
      today={longDateLagos()}
      counts={{ pending: stats.hospitals.pending ?? 0 }}
    >
      {children}
    </AppShell>
  );
}

export default function AdminLayout({ children }: { children: React.ReactNode }) {
  return (
    <Suspense fallback={<ShellFallback />}>
      <Shell>{children}</Shell>
    </Suspense>
  );
}
