import Link from "next/link";
import { DeclineCall } from "@/components/mother/DeclineCall";
import { AnswerIcon, IncomingCall } from "@/components/mother/IncomingCall";
import { RingWatcher } from "@/components/mother/RingWatcher";
import { getMotherSupport, whoRingsHer } from "@/lib/api";

/** Shows a signed-in person's own data, so it waits for the backend (no static shell). */
export const instant = false;

export const metadata = { title: "Incoming CareLine call" };

export default async function IncomingCallPage({ searchParams }: PageProps<"/mother/call/incoming">) {
  const byNurse = (await searchParams).by === "nurse";
  const [s, nurse] = await Promise.all([getMotherSupport(), byNurse ? whoRingsHer() : null]);
  return (
    <>
      <RingWatcher />
      <IncomingCall
        from="Your clinic is calling"
        title={byNurse ? (nurse ?? "Your nurse") : "CareLine health check"}
        lines={byNurse ? ["Your nurse", s.facilityName] : [s.facilityName, s.careLinePhone]}
        about={byNurse ? "This is a person from your clinic, not the AI assistant. The call is not recorded." : "Your friendly check-in for you and your baby. It takes about 2 minutes, in your preferred language."}
        decline={<DeclineCall />}
        answer={
          <Link href={byNurse ? "/mother/call/active?by=nurse" : "/mother/call/active"} replace prefetch={false} aria-label="Accept call" className="relative w-[72px] h-[72px]">
            <AnswerIcon />
          </Link>
        }
      />
    </>
  );
}
