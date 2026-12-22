import { ActiveCall } from "@/components/mother/ActiveCall";
import { getMotherHome } from "@/lib/api";

/** Shows a signed-in person's own data, so it waits for the backend (no static shell). */
export const instant = false;

export const metadata = { title: "CareLine call in progress" };

export default async function ActiveCallPage() {
  const h = await getMotherHome();
  return <ActiveCall hospital={h.hospital} />;
}
