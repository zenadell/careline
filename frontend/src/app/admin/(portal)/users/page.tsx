import { UsersView } from "@/components/admin/UsersView";
import { StatCard } from "@/components/dashboard/widgets";
import { PageHeader } from "@/components/ui/PageHeader";
import { getAdminMe, listAdminUsers } from "@/lib/api/admin";

export const instant = false;
export const metadata = { title: "Users — CareLine Admin" };

export default async function UsersPage() {
  const [users, me] = await Promise.all([listAdminUsers(), getAdminMe()]);
  const active = users.filter((u) => u.is_active).length;
  const mfa = users.filter((u) => u.mfa_enabled).length;
  const locked = users.filter((u) => u.locked).length;
  return (
    <>
      <PageHeader title="Users" description="Every staff and admin account across all facilities" />
      <section aria-label="Account figures" className="grid grid-cols-1 sm:grid-cols-3 gap-5">
        <StatCard hero icon="group" label="Active accounts" value={active} caption={`of ${users.length} accounts`} chip={{ text: `${users.length - active} off`, tone: "neutral" }} />
        <StatCard icon="verified_user" label="2-step sign-in on" value={mfa} caption="accounts protected by an authenticator" chip={{ text: `${Math.round((mfa / Math.max(1, users.length)) * 100)}%`, tone: "up" }} delay={0.05} />
        <StatCard icon="lock" label="Locked out" value={locked} caption="too many wrong passwords" chip={locked ? { text: "Unlock below", tone: "alert" } : { text: "None", tone: "up" }} delay={0.1} />
      </section>
      <UsersView users={users} selfId={me.id} />
    </>
  );
}
