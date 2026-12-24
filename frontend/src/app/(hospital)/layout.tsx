import { connection } from "next/server";
import { Suspense } from "react";
import { AppShell } from "@/components/dashboard/AppShell";
import { ClinicPhone } from "@/components/hospital/ClinicPhone";
import { ShellFallback } from "@/components/dashboard/ShellFallback";
import { getCurrentUser, getFacilities, getOpenAlertCount } from "@/lib/api";
import { greetingLagos, longDateLagos } from "@/lib/api/map";

/** Shows a signed-in person's own data, so it waits for the backend (no static shell). */
export const instant = false;

async function Shell({ children }: { children: React.ReactNode }) {
  await connection(); // the greeting and date depend on the time of the request
  const [user, facilities, alertCount] = await Promise.all([getCurrentUser(), getFacilities(), getOpenAlertCount()]);
  return (
    <AppShell
      portal="hospital"
      user={{ name: user.name, initials: user.initials, role: user.role }}
      greeting={greetingLagos()}
      today={longDateLagos()}
      counts={{ alerts: alertCount }}
      facilities={facilities}
      facilityId={user.facilityId}
    >
      {children}
      {user.permissions.includes("alerts:act") && <ClinicPhone />}
    </AppShell>
  );
}

export default function HospitalLayout({ children }: { children: React.ReactNode }) {
  return (
    <Suspense fallback={<ShellFallback />}>
      <Shell>{children}</Shell>
    </Suspense>
  );
}
