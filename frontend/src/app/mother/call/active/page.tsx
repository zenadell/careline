import { ActiveCall } from "@/components/mother/ActiveCall";
import { getMotherHome } from "@/lib/api";

/** Shows a signed-in person's own data, so it waits for the backend (no static shell). */
export const instant = false;

export const metadata = { title: "CareLine call in progress" };

export default async function ActiveCallPage({ searchParams }: PageProps<"/mother/call/active">) {
  const [h, sp] = await Promise.all([getMotherHome(), searchParams]);
  return <ActiveCall hospital={h.hospital} kind={sp.by === "nurse" ? "nurse" : "checkin"} />;
}
