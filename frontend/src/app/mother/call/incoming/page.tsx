import Link from "next/link";
import { DeclineCall } from "@/components/mother/DeclineCall";
import { AnswerIcon, IncomingCall } from "@/components/mother/IncomingCall";
import { RingWatcher } from "@/components/mother/RingWatcher";
import { getMotherSupport } from "@/lib/api";

/** Shows a signed-in person's own data, so it waits for the backend (no static shell). */
export const instant = false;

export const metadata = { title: "Incoming CareLine call" };

export default async function IncomingCallPage() {
  const s = await getMotherSupport();
  return (
    <>
      <RingWatcher />
      <IncomingCall
        from="Your clinic is calling"
        title="CareLine health check"
        lines={[s.facilityName, s.careLinePhone]}
        about="Your friendly check-in for you and your baby. It takes about 2 minutes, in your preferred language."
        decline={<DeclineCall />}
        answer={
          <Link href="/mother/call/active" replace prefetch={false} aria-label="Accept call" className="relative w-[72px] h-[72px]">
            <AnswerIcon />
          </Link>
        }
      />
    </>
  );
}
