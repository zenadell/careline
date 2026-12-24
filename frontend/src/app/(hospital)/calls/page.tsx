import { CallHistory } from "@/components/hospital/CallHistory";
import { PAGE_SIZE, Pager, pageParam } from "@/components/ui/Pager";
import { listCallsPage } from "@/lib/api";

/** Shows a signed-in person's own data, so it waits for the backend (no static shell). */
export const instant = false;

export const metadata = { title: "Calls & Conversation History — CareLine" };

export default async function CallsPage({ searchParams }: PageProps<"/calls">) {
  const sp = await searchParams;
  const wanted = typeof sp.call === "string" ? sp.call : undefined;
  const page = pageParam(sp.page);
  const { calls, total, opened } = await listCallsPage(page, PAGE_SIZE, wanted);
  return (
    <CallHistory
      key={page}
      calls={calls}
      opened={opened}
      openId={wanted ?? calls[0]?.id}
      chosen={Boolean(wanted)}
      page={page}
      pager={<Pager page={page} total={total} basePath="/calls" noun="calls" />}
    />
  );
}
