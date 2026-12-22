import { BabyWeekExplorer } from "@/components/mother/BabyWeekExplorer";
import { MobileFrame } from "@/components/mother/MobileFrame";
import { getBabyWeeks, getMotherHome } from "@/lib/api";

/** Shows a signed-in person's own data, so it waits for the backend (no static shell). */
export const instant = false;

export const metadata = { title: "My Baby — CareLine Mother" };

export default async function MotherBabyPage() {
  const [weeks, home] = await Promise.all([getBabyWeeks(), getMotherHome()]);
  return (
    <MobileFrame>
      <BabyWeekExplorer weeks={weeks} currentWeek={home.journey.week} />
    </MobileFrame>
  );
}
