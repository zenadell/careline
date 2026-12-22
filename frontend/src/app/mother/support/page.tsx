import { Reveal } from "@/components/motion/Motion";
import { CallbackButton } from "@/components/mother/CallbackButton";
import { Content, IconBadge, MobileFrame, MobileHeader, SoftCard } from "@/components/mother/MobileFrame";
import { getMotherSupport } from "@/lib/api";

/** Shows a signed-in person's own data, so it waits for the backend (no static shell). */
export const instant = false;

export const metadata = { title: "Help & Support — CareLine Mother" };

const tel = (n: string) => `tel:${n.replace(/\s/g, "")}`;

export default async function MotherSupportPage() {
  const s = await getMotherSupport();
  return (
    <MobileFrame>
      <MobileHeader title="We're here for you" subtitle="Reach your care team anytime by phone" icon="headset" />
      <Content className="grid grid-cols-1 lg:grid-cols-12 gap-gutter-md lg:gap-gutter-lg items-start">
        {/* Emergency guidance stays clear and urgent */}
        <Reveal as="section" className="lg:col-span-5 rounded-[28px] bg-critical-container border-2 border-critical/40 p-gutter-md lg:p-gutter-lg flex flex-col gap-3">
          <div className="flex items-center gap-3">
            <IconBadge icon="exclamation-triangle-fill" tone="critical" className="!bg-surface-card" />
            <h2 className="font-headline text-headline-md text-on-critical-container">Go to the hospital immediately if…</h2>
          </div>
          <p className="text-body-lg text-on-critical-container">{s.emergencyText}</p>
          <a href={tel(s.facilityPhone)} className="min-h-14 rounded-full bg-critical text-on-critical flex items-center justify-center gap-2 font-label text-label-lg hover:opacity-90">
            <i className="bi bi-telephone-outbound-fill" aria-hidden="true" /> Call the hospital now
          </a>
        </Reveal>

        <section className="lg:col-span-7 flex flex-col gap-gutter-md">
          <Reveal delay={0.08}>
            <a href={tel(s.careLinePhone)} className="group w-full min-h-16 pl-gutter-md pr-2 py-2 rounded-full bg-primary text-on-primary flex items-center justify-between transition-transform duration-surface-enter hover:-translate-y-0.5">
              <span className="flex items-center gap-3">
                <span className="relative w-11 h-11">
                  <span className="absolute inset-0 rounded-full bg-on-primary/25 cl-pulse-ring" />
                  <span className="relative w-11 h-11 rounded-full bg-on-primary/15 flex items-center justify-center text-lg">
                    <i className="bi bi-telephone-fill" aria-hidden="true" />
                  </span>
                </span>
                <span>
                  <span className="block font-label text-label-lg">Call CareLine now</span>
                  <span className="block font-mono text-mono-sm opacity-85">{s.careLinePhone}</span>
                </span>
              </span>
              <span className="w-12 h-12 rounded-full bg-peach text-on-peach flex items-center justify-center transition-transform duration-surface-enter group-hover:translate-x-1">
                <i className="bi bi-arrow-right" aria-hidden="true" />
              </span>
            </a>
          </Reveal>
          <Reveal delay={0.14}>
            <CallbackButton variant="soft" clinicPhone={s.facilityPhone} />
          </Reveal>
          <SoftCard delay={0.2} className="flex items-center gap-gutter-md">
            <IconBadge icon="hospital" tone="peach" size="lg" className="!w-16 !h-16" />
            <div className="flex flex-col gap-0.5">
              <span className="font-label text-label-md text-text-secondary">Your hospital</span>
              <span className="font-headline text-headline-sm text-dark-wine">{s.facilityName}</span>
              <span className="text-body-sm text-text-secondary">{s.facilityAddress}</span>
              <a href={tel(s.facilityPhone)} className="font-mono text-mono-md text-primary pt-1 hover:underline">
                {s.facilityPhone}
              </a>
            </div>
          </SoftCard>
          <SoftCard delay={0.26} className="flex items-start gap-3 !bg-peach-soft">
            <IconBadge icon="translate" tone="peach" size="sm" className="!bg-surface-card" />
            <p className="text-body-md text-on-surface">CareLine calls you on your normal phone line — no smartphone or data needed. Speak in the language you are most comfortable with.</p>
          </SoftCard>
        </section>
      </Content>
    </MobileFrame>
  );
}
