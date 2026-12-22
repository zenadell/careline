import Link from "next/link";
import { Reveal } from "@/components/motion/Motion";
import { SleepingBaby } from "@/components/mother/SleepingBaby";
import { getMotherSupport } from "@/lib/api";

/** Shows a signed-in person's own data, so it waits for the backend (no static shell). */
export const instant = false;

export const metadata = { title: "Incoming CareLine call" };

const FLOAT = [
  { icon: "heart-fill", pos: "top-[14%] left-[10%]", d: "0s" },
  { icon: "stars", pos: "top-[22%] right-[12%]", d: "1s" },
  { icon: "balloon-heart-fill", pos: "bottom-[30%] left-[8%]", d: "2s" },
  { icon: "moon-stars-fill", pos: "bottom-[36%] right-[9%]", d: "0.5s" },
];

/* Always a deep night-wine screen, in light and dark mode. */
export default async function IncomingCallPage() {
  const s = await getMotherSupport();
  return (
    <div className="relative min-h-screen overflow-hidden bg-[radial-gradient(circle_at_50%_30%,#8F1D3D_0%,#4A0B20_55%,#22060F_100%)] text-white">
      {FLOAT.map((f) => (
        <span key={f.icon} aria-hidden="true" className={`absolute ${f.pos} w-14 h-14 lg:w-20 lg:h-20 rounded-full bg-white/10 text-[#F9C79B] text-2xl lg:text-3xl flex items-center justify-center cl-float-x`} style={{ animationDelay: f.d }}>
          <i className={`bi bi-${f.icon}`} />
        </span>
      ))}
      <main className="relative min-h-screen max-w-3xl mx-auto px-gutter-lg py-gutter-xl lg:py-section flex flex-col justify-between lg:justify-center lg:gap-section items-center text-center">
        <Reveal className="flex flex-col items-center gap-3 pt-4">
          <span className="px-gutter-md py-1.5 rounded-full bg-white/15 font-label text-label-md">Incoming healthcare follow-up</span>
          <p className="text-body-sm text-[#F8E9ED]">Normal phone call • No internet required</p>
        </Reveal>
        <div className="flex flex-col items-center gap-6">
          <div className="relative w-40 h-40 lg:w-48 lg:h-48">
            <span className="absolute inset-0 rounded-full bg-[#B83259]/50 cl-pulse-ring" />
            <span className="absolute inset-0 rounded-full bg-[#F9C79B]/40 cl-pulse-ring" style={{ animationDelay: "1.2s" }} />
            <span className="relative w-full h-full rounded-full bg-[radial-gradient(circle_at_35%_30%,#fff_0%,#FDE8D7_40%,#F3B7C3_100%)] flex items-center justify-center cl-breathe p-3">
              <SleepingBaby className="w-full h-full" />
            </span>
          </div>
          <Reveal delay={0.12} className="flex flex-col gap-1.5">
            <h1 className="font-headline text-display-lg-mobile lg:text-display-lg">CareLine health check</h1>
            <p className="text-body-lg text-[#F8E9ED]">{s.facilityName}</p>
            <p className="font-mono text-mono-md text-[#F8E9ED]/90">{s.careLinePhone}</p>
          </Reveal>
          <Reveal delay={0.2} className="max-w-sm px-gutter-md py-3 rounded-[24px] bg-white/10 text-body-md flex items-start gap-2 text-left">
            <i className="bi bi-heart-fill text-[#F9C79B] mt-0.5" aria-hidden="true" />
            Your friendly check-in for you and your baby. It takes about 2 minutes, in your preferred language.
          </Reveal>
        </div>
        <Reveal delay={0.28} className="w-full max-w-md flex items-center justify-around pb-6 lg:pb-0">
          <div className="flex flex-col items-center gap-2">
            <Link href="/mother" aria-label="Decline call" className="w-[72px] h-[72px] rounded-full bg-[#C62828] text-white text-3xl flex items-center justify-center shadow-lg transition-transform duration-surface-enter hover:scale-105">
              <i className="bi bi-telephone-x-fill" aria-hidden="true" />
            </Link>
            <span className="font-label text-label-md text-[#F8E9ED]">Decline</span>
          </div>
          <div className="flex flex-col items-center gap-2">
            <Link href="/mother/call/active" aria-label="Accept call" className="relative w-[72px] h-[72px]">
              <span className="absolute inset-0 rounded-full bg-[#25845A]/60 cl-pulse-ring" />
              <span className="relative w-full h-full rounded-full bg-[#25845A] text-white text-3xl flex items-center justify-center shadow-lg cl-heartbeat">
                <i className="bi bi-telephone-fill" aria-hidden="true" />
              </span>
            </Link>
            <span className="font-label text-label-md">Accept call</span>
          </div>
        </Reveal>
      </main>
    </div>
  );
}
