import { FollowUpManager } from "@/components/hospital/FollowUpManager";
import { getCurrentUser, listFollowUps, listPatients } from "@/lib/api";

/** Shows a signed-in person's own data, so it waits for the backend (no static shell). */
export const instant = false;

export const metadata = { title: "Follow-up Management — CareLine" };

export default async function FollowUpsPage() {
  const [fu, patients, me] = await Promise.all([listFollowUps(), listPatients(), getCurrentUser()]);
  return (
    <FollowUpManager
      items={fu.items}
      totals={fu.totals}
      purposes={fu.purposes}
      patients={patients.filter((p) => p.status.tone !== "neutral").map((p) => ({ id: p.id, name: p.name, ref: p.ref }))}
      canSchedule={me.permissions.includes("followups:write")}
    />
  );
}
