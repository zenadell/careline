import Link from "next/link";
import { CountUp, Reveal } from "@/components/motion/Motion";
import { BabyOrb } from "@/components/mother/BabyOrb";
import { CallbackButton } from "@/components/mother/CallbackButton";
import { HelpNow } from "@/components/mother/HelpNow";
import { InviteFamily } from "@/components/mother/InviteFamily";
import { KickCounter } from "@/components/mother/KickCounter";
import { Content, IconBadge, MobileFrame, SoftCard } from "@/components/mother/MobileFrame";
import { ProgressRing } from "@/components/mother/ProgressRing";
import { RingWhenClosed } from "@/components/mother/RingWhenClosed";
import { TellPregnancy } from "@/components/mother/TellPregnancy";
import { getMotherHome, getMotherSupport } from "@/lib/api";
import { aFruit, babyWeekFor } from "@/lib/content/babyWeeks";

/** Shows a signed-in person's own data, so it waits for the backend (no static shell). */
export const instant = false;

export const metadata = { title: "CareLine Mother" };

const ordinal = (n: number) => ["1st", "2nd", "3rd"][n - 1];

export default async function MotherHomePage() {
  const [h, support] = await Promise.all([getMotherHome(), getMotherSupport()]);
  const j = h.journey;
  const baby = babyWeekFor(Math.min(40, Math.max(4, j.week)));
  const apptDate = h.nextAppointment.date ? new Date(`${h.nextAppointment.date}T00:00:00Z`) : null;
  const apptDay = apptDate ? String(apptDate.getUTCDate()) : "";
  const apptMonth = apptDate ? apptDate.toLocaleString("en-GB", { month: "short", timeZone: "UTC" }) : "";

  return (
    <MobileFrame>
      <Content className="flex flex-col gap-gutter-md lg:gap-gutter-lg">
        {/* Greeting */}
        <Reveal className="flex items-start justify-between gap-3 pt-gutter-sm">
          <div className="min-w-0">
            <p className="text-body-lg text-text-secondary flex items-center gap-2">
              <i className="bi bi-sun-fill text-peach" aria-hidden="true" /> Hello <strong className="text-dark-wine">{h.firstName}</strong>
            </p>
            <h1 className="font-headline text-headline-lg lg:text-display-lg text-dark-wine">{h.stage === "pregnant" ? "how\u2019s your bump today?" : "how are you today?"}</h1>
          </div>
        </Reveal>

        <Reveal delay={0.04}>
          <HelpNow />
        </Reveal>

        <RingWhenClosed portal="mother" quietWhenOn />
        {h.stage === "unknown" && <TellPregnancy />}
        {h.contact && !h.contact.joined && <InviteFamily firstName={h.contact.firstName} joined={false} me={h.firstName} />}
        {h.stage === "born" && (
          <SoftCard delay={0.08} className="!bg-rose-soft flex items-center gap-gutter-md">
            <IconBadge icon="balloon-heart-fill" />
            <div>
              <h2 className="font-headline text-headline-md text-dark-wine">Your baby is here</h2>
              <p className="text-body-md text-on-surface">Born on {h.bornOn}. CareLine keeps calling to hear how you both are.</p>
            </div>
          </SoftCard>
        )}

        {/* Hero: this week with baby */}
        {h.stage === "pregnant" && <Reveal delay={0.08} as="section" className="relative overflow-hidden rounded-[32px] bg-gradient-to-br from-rose-soft via-peach-soft to-surface-card p-gutter-lg lg:p-section cl-soft-shadow border border-outline-variant/60">
          <div className="flex items-center gap-gutter-sm lg:grid lg:grid-cols-2 lg:gap-section">
            <div className="flex-1 flex flex-col gap-3 lg:gap-gutter-md min-w-0">
              <span className="font-label text-label-lg text-primary flex items-center gap-2">
                <i className="bi bi-stars" aria-hidden="true" /> Baby of the week
              </span>
              <div className="flex items-end gap-2">
                <CountUp value={j.week} className="font-headline font-extrabold text-[64px] leading-[0.9] lg:text-[112px] text-dark-wine tabular-nums" />
                <span className="pb-2 font-label text-label-lg text-text-secondary">weeks{j.day ? ` + ${j.day} day${j.day > 1 ? "s" : ""}` : ""}</span>
              </div>
              <div className="flex flex-wrap gap-2">
                <span className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full bg-surface-card font-label text-label-md text-dark-wine">
                  <i className="bi bi-basket2-fill text-peach" aria-hidden="true" /> Size of {aFruit(baby.fruit)}
                </span>
                <span className="px-3 py-1.5 rounded-full bg-dark-wine text-on-dark-wine font-label text-label-md">{ordinal(j.trimester)} trimester</span>
              </div>
              <p className="hidden sm:block text-body-lg text-on-surface max-w-md">{baby.baby}</p>
              <Link href="/mother/baby" className="group mt-1 inline-flex items-center justify-between gap-gutter-md self-start bg-surface-card rounded-full pl-gutter-md pr-1.5 py-1.5 cl-soft-shadow transition-transform duration-surface-enter hover:-translate-y-0.5">
                <span>
                  <span className="block font-label text-label-sm text-text-secondary">Weight &amp; length</span>
                  <span className="block font-headline text-headline-sm text-dark-wine">
                    {baby.weight} • {baby.length}
                  </span>
                </span>
                <span className="w-10 h-10 rounded-full bg-primary text-on-primary flex items-center justify-center transition-transform duration-surface-enter group-hover:rotate-45">
                  <i className="bi bi-arrow-up-right" aria-hidden="true" />
                  <span className="sr-only">See my baby this week</span>
                </span>
              </Link>
            </div>
            <div className="shrink-0 lg:hidden -mr-2">
              <BabyOrb size="sm" bubbles={false} />
            </div>
            <div className="hidden lg:block">
              <BabyOrb size="lg" />
            </div>
          </div>
        </Reveal>}

        {/* Countdown • call • kicks */}
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-gutter-md lg:gap-gutter-lg">
          {h.stage === "pregnant" && <SoftCard delay={0.16} className="flex items-center gap-gutter-md">
            <ProgressRing value={j.progress} size={104}>
              <span className="font-headline text-headline-md text-dark-wine tabular-nums">
                <CountUp value={Math.round(j.progress * 100)} />%
              </span>
              <span className="font-label text-label-sm text-text-secondary">of journey</span>
            </ProgressRing>
            <div className="flex flex-col gap-1">
              <span className="font-label text-label-md text-text-secondary">Estimated due date</span>
              <span className="font-headline text-headline-md text-dark-wine">{j.edd}</span>
              <span className="inline-flex items-center gap-1.5 text-body-md text-primary font-semibold">
                <i className="bi bi-hourglass-split" aria-hidden="true" /> <CountUp value={j.daysToGo} /> days to go
              </span>
            </div>
          </SoftCard>}

          <SoftCard delay={0.22} className="!bg-rose-soft flex items-center justify-between gap-3">
            <div className="flex flex-col gap-1">
              <span className="font-label text-label-md text-dark-wine">Upcoming CareLine call</span>
              <span className="font-headline text-headline-md text-dark-wine">{h.upcomingCall.when}</span>
              <span className="text-body-sm text-on-soft-blush">{h.upcomingCall.phoneHint}</span>
            </div>
            <IconBadge icon="telephone-fill" />
          </SoftCard>

          {h.stage === "pregnant" && <Reveal delay={0.28} className="sm:col-span-2 lg:col-span-1">
            <KickCounter compact />
          </Reveal>}
        </div>

        {/* Next checkup bar */}
        <Reveal delay={0.34} as="section" className="relative overflow-hidden rounded-[28px] bg-gradient-to-r from-[#4A0B20] to-[#8F1D3D] text-white p-gutter-md lg:px-gutter-xl flex items-center gap-gutter-md cl-soft-shadow">
          <span className="w-14 h-14 rounded-full bg-peach text-on-peach flex flex-col items-center justify-center shrink-0 leading-none">
            {apptDate ? (
              <>
                <span className="font-headline text-headline-md">{apptDay}</span>
                <span className="font-label text-[10px] uppercase">{apptMonth}</span>
              </>
            ) : (
              <i className="bi bi-calendar-heart text-xl" aria-hidden="true" />
            )}
          </span>
          <div className="flex-1 min-w-0">
            <div className="font-headline text-headline-sm">Next checkup</div>
            <div className="text-body-sm text-white/80">
              {h.nextAppointment.when} • {h.nextAppointment.where}
            </div>
          </div>
          <span aria-hidden="true" className="hidden sm:flex w-14 h-14 rounded-full bg-white/15 items-center justify-center text-2xl cl-float">
            <i className="bi bi-calendar-heart" />
          </span>
          <span className="absolute inset-0 cl-shimmer pointer-events-none" aria-hidden="true" />
        </Reveal>

        <div className="grid grid-cols-1 lg:grid-cols-2 gap-gutter-md lg:gap-gutter-lg items-start">
          <SoftCard delay={0.4} className="flex flex-col gap-3">
            <h2 className="font-headline text-headline-sm text-on-surface">Gentle reminders</h2>
            {h.reminders.map((r) => (
              <div key={r.text} className={`flex items-start gap-3 p-3 rounded-[20px] ${r.urgent ? "bg-critical-container" : "bg-peach-soft"}`}>
                <IconBadge icon={r.urgent ? "exclamation-triangle-fill" : "capsule"} tone={r.urgent ? "critical" : "peach"} size="sm" className="!bg-surface-card" />
                <span className={`text-body-md pt-1.5 ${r.urgent ? "text-on-critical-container font-semibold" : "text-on-surface"}`}>{r.text}</span>
              </div>
            ))}
          </SoftCard>

          <Reveal delay={0.46} className="flex flex-col gap-gutter-md">
            <CallbackButton variant="primary" clinicPhone={support.facilityPhone} />
            <Link href="/mother/call/clinic" prefetch={false} className="w-full min-h-14 px-gutter-md rounded-full bg-surface-card text-primary flex items-center justify-center gap-2 font-label text-label-lg cl-soft-shadow border border-outline-variant/60 transition-transform duration-surface-enter hover:-translate-y-0.5">
              <i className="bi bi-telephone-fill" aria-hidden="true" /> Call my clinic now
            </Link>
            <SoftCard className="flex flex-col gap-2">
              <div className="flex items-center justify-between">
                <h2 className="font-headline text-headline-sm text-on-surface">Recent activity</h2>
                <Link href="/mother/history" className="font-label text-label-md text-primary">
                  See all
                </Link>
              </div>
              {h.recentActivity.map((a) => (
                <Link key={a.title} href="/mother/history" className="group flex items-center gap-3 py-1.5">
                  <IconBadge icon="chat-heart-fill" size="sm" />
                  <span className="flex-1">
                    <span className="block font-label text-label-lg text-on-surface">{a.title}</span>
                    <span className="block text-body-sm text-text-secondary">{a.when}</span>
                  </span>
                  <i className="bi bi-chevron-right text-primary transition-transform duration-surface-enter group-hover:translate-x-1" aria-hidden="true" />
                </Link>
              ))}
            </SoftCard>
          </Reveal>
        </div>
      </Content>
    </MobileFrame>
  );
}
