import { FollowUpManager } from "@/components/hospital/FollowUpManager";
import { PAGE_SIZE, Pager, pageParam } from "@/components/ui/Pager";
import { FOLLOW_UP_TABS, getCurrentUser, listAssignableStaff, listFollowUpsPage, listPatients, type FollowUpTab } from "@/lib/api";

/** Shows a signed-in person's own data, so it waits for the backend (no static shell). */
export const instant = false;

export const metadata = { title: "Follow-up Management — CareLine" };

export default async function FollowUpsPage({ searchParams }: PageProps<"/follow-ups">) {
  const sp = await searchParams;
  const tab: FollowUpTab = FOLLOW_UP_TABS.find((t) => t === sp.tab) ?? "all";
  const page = pageParam(sp.page);
  const [fu, patients, me, staff] = await Promise.all([listFollowUpsPage(tab, page, PAGE_SIZE), listPatients(), getCurrentUser(), listAssignableStaff()]);
  return (
    <FollowUpManager
      key={`${tab}-${page}`}
      items={fu.items}
      counts={fu.counts}
      tab={tab}
      purposes={fu.purposes}
      patients={patients.filter((p) => p.status.tone !== "neutral").map((p) => ({ id: p.id, name: p.name, ref: p.ref }))}
      staff={staff}
      canSchedule={me.permissions.includes("followups:write")}
      pager={<Pager page={page} total={fu.total} basePath="/follow-ups" params={{ tab: tab === "all" ? undefined : tab }} noun="calls" />}
    />
  );
}
