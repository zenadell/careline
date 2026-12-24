import { BabyWeekExplorer } from "@/components/mother/BabyWeekExplorer";
import { Content, MobileFrame } from "@/components/mother/MobileFrame";
import { TellPregnancy } from "@/components/mother/TellPregnancy";
import { getBabyWeeks, getMotherHome } from "@/lib/api";

/** Shows a signed-in person's own data, so it waits for the backend (no static shell). */
export const instant = false;

export const metadata = { title: "My Baby — CareLine Mother" };

export default async function MotherBabyPage() {
  const [weeks, home] = await Promise.all([getBabyWeeks(), getMotherHome()]);
  return (
    <MobileFrame>
      {home.stage === "unknown" && <Content><TellPregnancy /></Content>}
      <BabyWeekExplorer weeks={weeks} currentWeek={home.journey.week} />
    </MobileFrame>
  );
}
