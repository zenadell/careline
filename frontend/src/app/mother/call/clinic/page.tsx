import { ActiveCall } from "@/components/mother/ActiveCall";
import { getMotherSupport } from "@/lib/api";

/** Shows a signed-in person's own data, so it waits for the backend (no static shell). */
export const instant = false;

export const metadata = { title: "Call my clinic — CareLine" };

export default async function ClinicCallPage() {
  return <ActiveCall hospital={(await getMotherSupport()).facilityName} kind="clinic" />;
}
