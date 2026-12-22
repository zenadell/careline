import { HistoryList } from "@/components/mother/HistoryList";
import { Content, MobileFrame, MobileHeader } from "@/components/mother/MobileFrame";
import { getMotherHistory } from "@/lib/api";

/** Shows a signed-in person's own data, so it waits for the backend (no static shell). */
export const instant = false;

export const metadata = { title: "My Calls — CareLine Mother" };

export default async function MotherHistoryPage() {
  const items = await getMotherHistory();
  return (
    <MobileFrame>
      <MobileHeader title="My calls & check-ins" subtitle="Every CareLine call and reminder, in one place" icon="telephone-inbound-fill" />
      <Content className="flex flex-col gap-gutter-md">
        <HistoryList items={items} />
      </Content>
    </MobileFrame>
  );
}
