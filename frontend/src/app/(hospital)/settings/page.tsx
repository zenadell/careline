import { SettingsView } from "@/components/hospital/SettingsView";
import { getCurrentUser, listStaff } from "@/lib/api";

/** Shows a signed-in person's own data, so it waits for the backend (no static shell). */
export const instant = false;

export const metadata = { title: "Team & Facility Settings — CareLine" };

export default async function SettingsPage() {
  const [{ staff, roles, settings }, me] = await Promise.all([listStaff(), getCurrentUser()]);
  return <SettingsView staff={staff} roles={roles} settings={settings} canManage={me.permissions.includes("staff:manage")} currentUserId={me.id} />;
}
