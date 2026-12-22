import { AppointmentsView } from "@/components/hospital/AppointmentsView";
import { getCurrentUser, listAppointments } from "@/lib/api";

/** Shows a signed-in person's own data, so it waits for the backend (no static shell). */
export const instant = false;

export const metadata = { title: "Appointments & Reminders — CareLine" };

export default async function AppointmentsPage() {
  const [items, me] = await Promise.all([listAppointments(), getCurrentUser()]);
  return <AppointmentsView items={items} canEdit={me.permissions.includes("patients:write")} />;
}
