import { Suspense } from "react";
import { HospitalShell } from "@/components/hospital/HospitalShell";
import { getCurrentUser, getFacilities, getOpenAlertCount } from "@/lib/api";

/** Shows a signed-in person's own data, so it waits for the backend (no static shell). */
export const instant = false;

async function Shell({ children }: { children: React.ReactNode }) {
  const [user, facilities, alertCount] = await Promise.all([getCurrentUser(), getFacilities(), getOpenAlertCount()]);
  return (
    <HospitalShell user={user} facilities={facilities} alertCount={alertCount}>
      {children}
    </HospitalShell>
  );
}

export default function HospitalLayout({ children }: { children: React.ReactNode }) {
  return (
    <Suspense
      fallback={
        <div className="min-h-screen flex items-center justify-center bg-surface" role="status">
          <span className="font-label text-label-lg text-text-secondary animate-pulse">Loading CareLine…</span>
        </div>
      }
    >
      <Shell>{children}</Shell>
    </Suspense>
  );
}
