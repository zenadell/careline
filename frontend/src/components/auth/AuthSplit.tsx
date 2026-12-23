"use client";

import { motion, type Variants } from "motion/react";
import Link from "next/link";
import { ThemeSwitch } from "@/components/theme/ThemeSwitch";
import { Icon } from "@/components/ui/Icon";
import { LogoMark } from "@/components/ui/Logo";

export type AuthScene = "staff" | "admin" | "register" | "mother";

const ease = [0.2, 0, 0, 1] as const;

/** Copy for the coloured story panel, one per portal. */
const STORY: Record<AuthScene, { lead: string; mark: string; tail: string; sub: string }> = {
  staff: { lead: "Every mother,", mark: "followed up.", tail: "", sub: "Voice check-ins in her own language, with danger signs flagged to your team the moment she reports them." },
  admin: { lead: "Run CareLine with", mark: "confidence.", tail: "", sub: "Approve facilities, manage accounts and watch every service from one calm place." },
  register: { lead: "Bring CareLine", mark: "to your clinic.", tail: "", sub: "Register in a few minutes. Our team checks every facility before it goes live." },
  mother: { lead: "Your pregnancy,", mark: "one call", tail: "at a time.", sub: "See your baby's journey, your next clinic visit and every CareLine call, all in one place." },
};

/**
 * Split sign-in layout. Desktop (lg+): the page is exactly one screen tall, the coloured
 * story panel on the left stays still, and only the form column scrolls when it is long.
 * Phones and tablets: the story panel is removed and the form gets the whole card.
 */
export function AuthSplit({
  scene,
  title,
  subtitle,
  badge,
  children,
  alternatives,
  footer,
  wide = false,
}: {
  scene: AuthScene;
  title: string;
  subtitle: string;
  badge?: string;
  children: React.ReactNode;
  /** "Or sign in as" links, shown where the template has social sign-in. */
  alternatives?: { href: string; label: string; icon: React.ReactNode }[];
  footer?: React.ReactNode;
  /** Long forms (registration) get a wider form column. */
  wide?: boolean;
}) {
  const s = STORY[scene];
  return (
    <div className="relative min-h-dvh lg:h-dvh lg:overflow-hidden bg-canvas flex items-center justify-center p-3 sm:p-6 lg:p-0 overflow-x-clip">
      <div aria-hidden className="pointer-events-none absolute -top-48 -left-40 w-[40rem] h-[40rem] rounded-full bg-[radial-gradient(circle,rgba(143,29,61,0.14),transparent_62%)] cl-breathe" />
      <div aria-hidden className="pointer-events-none absolute -bottom-56 -right-40 w-[40rem] h-[40rem] rounded-full bg-[radial-gradient(circle,rgba(249,199,155,0.28),transparent_62%)] cl-breathe" style={{ animationDelay: "2s" }} />

      <motion.main
        initial={{ opacity: 0, y: 24, scale: 0.985 }}
        animate={{ opacity: 1, y: 0, scale: 1 }}
        transition={{ duration: 0.7, ease }}
        className="relative w-full max-w-lg rounded-[28px] sm:rounded-[36px] bg-surface-card p-2.5 sm:p-3 shadow-[0_40px_80px_-40px_rgba(74,11,32,0.35)] border border-outline-variant/50 grid grid-cols-1 overflow-hidden
          lg:max-w-none lg:h-dvh lg:rounded-none lg:p-0 lg:border-0 lg:shadow-none lg:grid-cols-[minmax(0,46fr)_minmax(0,54fr)] lg:gap-0"
      >
        <StoryPanel scene={scene} story={s} />

        <section className="relative min-h-0 lg:h-full lg:overflow-y-auto overscroll-contain [scrollbar-width:thin] [scrollbar-color:var(--color-outline-variant)_transparent]">
          <MobileAccent />
          {/* Zero-height sticky row: the switch stays in the corner while the form scrolls, without pushing it down. */}
          <div className="sticky top-0 z-20 h-0 flex justify-end pointer-events-none">
            <div className="pointer-events-auto mt-1 mr-1 lg:mt-4 lg:mr-4">
              <ThemeSwitch />
            </div>
          </div>
          <div className={`relative w-full min-h-full ${wide ? "max-w-xl" : "max-w-sm"} mx-auto flex flex-col justify-center gap-6 px-3 pb-8 pt-12 sm:px-6 lg:px-8 lg:py-14`}>
            <motion.header initial="hidden" animate="show" variants={stagger} className="flex flex-col items-center text-center gap-1.5">
              <motion.div variants={rise}>
                <Link href="/" className="inline-flex items-center gap-2.5 mb-4">
                  <span className="w-11 h-11 rounded-full cl-card-hero flex items-center justify-center shadow-[0_10px_22px_-10px_var(--color-glow)]">
                    <LogoMark size={22} />
                  </span>
                  <span className="font-headline text-[22px] font-bold text-on-surface">CareLine</span>
                  {badge && <span className="rounded-full bg-soft-blush px-2.5 py-0.5 font-label text-label-sm text-on-soft-blush">{badge}</span>}
                </Link>
              </motion.div>
              <motion.h1 variants={rise} className="font-headline text-[30px] leading-9 sm:text-[34px] sm:leading-10 font-extrabold tracking-tight text-on-surface">
                {title}
              </motion.h1>
              <motion.p variants={rise} className="text-body-md text-text-secondary">
                {subtitle}
              </motion.p>
            </motion.header>

            <motion.div initial={{ opacity: 0, y: 14 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.55, ease, delay: 0.25 }}>
              {children}
            </motion.div>

            {alternatives && alternatives.length > 0 && (
              <motion.div initial={{ opacity: 0 }} animate={{ opacity: 1 }} transition={{ delay: 0.45 }} className="flex flex-col gap-4">
                <div className="flex items-center gap-3 text-body-sm text-text-secondary">
                  <span className="h-px flex-1 bg-outline-variant" />
                  Or sign in as
                  <span className="h-px flex-1 bg-outline-variant" />
                </div>
                <div className={`grid gap-3 ${alternatives.length > 1 ? "grid-cols-2" : "grid-cols-1"}`}>
                  {alternatives.map((a) => (
                    <Link
                      key={a.href}
                      href={a.href}
                      className="group h-12 rounded-2xl border border-outline-variant bg-surface-card flex items-center justify-center gap-2 font-label text-label-lg text-on-surface transition-all hover:-translate-y-0.5 hover:border-primary/40 hover:shadow-[0_12px_24px_-16px_var(--color-glow)] active:scale-[0.98]"
                    >
                      <span className="text-primary transition-transform group-hover:scale-110">{a.icon}</span>
                      {a.label}
                    </Link>
                  ))}
                </div>
              </motion.div>
            )}

            {footer && (
              <motion.div initial={{ opacity: 0 }} animate={{ opacity: 1 }} transition={{ delay: 0.55 }} className="text-center text-body-sm text-text-secondary flex flex-col gap-1">
                {footer}
              </motion.div>
            )}
          </div>
        </section>
      </motion.main>
    </div>
  );
}

/**
 * Phones only: a soft wine glow and a heartbeat line that draws itself behind the logo,
 * so the form still feels like CareLine without the story panel.
 */
function MobileAccent() {
  return (
    <div aria-hidden className="lg:hidden pointer-events-none absolute inset-x-0 top-0 h-56 overflow-hidden rounded-t-[22px]">
      <motion.div
        initial={{ opacity: 0, scale: 0.8 }}
        animate={{ opacity: 1, scale: 1 }}
        transition={{ duration: 1.2, ease }}
        className="absolute -top-28 left-1/2 -translate-x-1/2 w-[30rem] h-[22rem] rounded-full bg-[radial-gradient(closest-side,rgba(184,50,89,0.22),rgba(249,199,155,0.14)_60%,transparent)] cl-breathe"
      />
      <svg viewBox="0 0 400 80" preserveAspectRatio="none" className="absolute inset-x-0 top-16 w-full h-16 opacity-50">
        <motion.path
          d="M0 40 H140 L158 40 L170 14 L186 66 L200 28 L212 40 H400"
          fill="none"
          stroke="var(--color-berry-accent)"
          strokeWidth="2"
          strokeLinecap="round"
          strokeLinejoin="round"
          initial={{ pathLength: 0, opacity: 0 }}
          animate={{ pathLength: 1, opacity: 1 }}
          transition={{ duration: 1.6, ease, delay: 0.2 }}
        />
      </svg>
    </div>
  );
}

const stagger: Variants = { hidden: {}, show: { transition: { staggerChildren: 0.08, delayChildren: 0.1 } } };
const rise: Variants = { hidden: { opacity: 0, y: 12 }, show: { opacity: 1, y: 0, transition: { duration: 0.5, ease } } };

function StoryPanel({ scene, story }: { scene: AuthScene; story: (typeof STORY)[AuthScene] }) {
  const words = story.lead.split(" ");
  return (
    <motion.aside
      initial={{ opacity: 0, x: -20 }}
      animate={{ opacity: 1, x: 0 }}
      transition={{ duration: 0.8, ease, delay: 0.05 }}
      className="relative overflow-hidden rounded-r-[40px] text-white hidden lg:flex lg:h-dvh flex-col bg-[radial-gradient(120%_80%_at_85%_0%,#b83259_0%,transparent_55%),radial-gradient(90%_70%_at_0%_100%,#f2a07b_0%,transparent_60%),linear-gradient(160deg,#4a0b20_0%,#6d102b_45%,#8f1d3d_100%)]"
    >
      {/* Fine grain, like the template's paper texture. */}
      <span
        aria-hidden
        className="absolute inset-0 opacity-[0.12] mix-blend-overlay"
        style={{ backgroundImage: "url(\"data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='140' height='140'%3E%3Cfilter id='n'%3E%3CfeTurbulence baseFrequency='.9' numOctaves='2'/%3E%3C/filter%3E%3Crect width='100%25' height='100%25' filter='url(%23n)'/%3E%3C/svg%3E\")" }}
      />
      <span aria-hidden className="absolute -right-16 -top-16 w-64 h-64 rounded-full border-[28px] border-white/[0.06]" />

      <div className="relative px-10 xl:px-14 pt-14 xl:pt-20 flex flex-col gap-5">
        <h2 className="font-headline font-extrabold tracking-tight text-[38px] leading-[1.1] xl:text-[44px]">
          {words.map((w, i) => (
            <motion.span key={`${w}-${i}`} className="inline-block mr-[0.25em]" initial={{ opacity: 0, y: 18 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.6, ease, delay: 0.25 + i * 0.08 }}>
              {w}
            </motion.span>
          ))}
          <span className="relative inline-block whitespace-nowrap">
            <motion.span className="inline-block" initial={{ opacity: 0, y: 18 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.6, ease, delay: 0.25 + words.length * 0.08 }}>
              {story.mark}
            </motion.span>
            <svg aria-hidden viewBox="0 0 220 18" preserveAspectRatio="none" className="absolute left-0 -bottom-2.5 w-full h-4 overflow-visible">
              <motion.path
                d="M3 13 C 50 4, 120 3, 217 9"
                fill="none"
                stroke="#fde8d7"
                strokeWidth="3.5"
                strokeLinecap="round"
                initial={{ pathLength: 0 }}
                animate={{ pathLength: 1 }}
                transition={{ duration: 0.9, ease, delay: 0.75 }}
              />
            </svg>
          </span>
          {story.tail && " "}
          {story.tail && (
            <motion.span className="inline-block" initial={{ opacity: 0, y: 18 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.6, ease, delay: 0.5 + words.length * 0.08 }}>
              {story.tail}
            </motion.span>
          )}
        </h2>
        <motion.p initial={{ opacity: 0 }} animate={{ opacity: 1 }} transition={{ delay: 0.9, duration: 0.6 }} className="max-w-sm text-body-md text-white/80">
          {story.sub}
        </motion.p>
      </div>

      <div className="relative flex-1 min-h-0">
        <Scene scene={scene} />
      </div>
    </motion.aside>
  );
}

/* ---------- Illustrations (drawn with HTML/SVG, animated) ---------- */

function FloatCard({ className = "", delay = 0, float = 0, children }: { className?: string; delay?: number; float?: number; children: React.ReactNode }) {
  return (
    <motion.div
      initial={{ opacity: 0, y: 30, scale: 0.92 }}
      animate={{ opacity: 1, y: 0, scale: 1 }}
      transition={{ type: "spring", stiffness: 140, damping: 18, delay }}
      className={`absolute ${className}`}
    >
      <div className="cl-float" style={{ animationDelay: `${float}s`, animationDuration: `${5 + float}s` }}>
        {children}
      </div>
    </motion.div>
  );
}

const glass = "rounded-2xl bg-white/95 text-[#2a0712] shadow-[0_24px_48px_-20px_rgba(20,0,8,0.6)] backdrop-blur";

function Wave({ bars = 18, tone = "bg-[#8f1d3d]" }: { bars?: number; tone?: string }) {
  return (
    <span className="flex items-center gap-[3px] h-7" aria-hidden>
      {Array.from({ length: bars }, (_, i) => (
        <span
          key={i}
          className={`w-[3px] rounded-full ${tone} cl-wave`}
          style={{ height: `${30 + ((i * 37) % 70)}%`, animationDelay: `${(i % 6) * 0.12}s` }}
        />
      ))}
    </span>
  );
}

function Scene({ scene }: { scene: AuthScene }) {
  if (scene === "admin") return <AdminScene />;
  if (scene === "register") return <RegisterScene />;
  if (scene === "mother") return <MotherScene />;
  return <StaffScene />;
}

/** A phone ringing the mother, the answered check-in, and an alert being handled. */
function StaffScene() {
  return (
    <>
      <PhoneMock delay={0.6} />
      <FloatCard className="left-8 top-[18%]" delay={0.9} float={0.4}>
        <div className={`${glass} px-4 py-3 w-56`}>
          <p className="flex items-center gap-2 text-[12px] font-semibold text-[#6d102b]">
            <span className="relative flex w-2 h-2">
              <span className="absolute inset-0 rounded-full bg-[#16a34a] animate-ping opacity-60" />
              <span className="relative w-2 h-2 rounded-full bg-[#16a34a]" />
            </span>
            Check-in answered · Pidgin
          </p>
          <div className="mt-2">
            <Wave />
          </div>
        </div>
      </FloatCard>
      <FloatCard className="left-10 bottom-[16%]" delay={1.15} float={1.1}>
        <div className={`${glass} px-4 py-3 w-60 flex items-center gap-3`}>
          <span className="w-10 h-10 rounded-xl bg-[#fde8d7] text-[#8f1d3d] flex items-center justify-center">
            <Icon name="verified" size={22} />
          </span>
          <span className="leading-tight">
            <span className="block text-[13px] font-bold">No danger sign reported</span>
            <span className="block text-[11px] text-[#7a5560]">on this call · 32 weeks</span>
          </span>
        </div>
      </FloatCard>
      <FloatCard className="right-6 bottom-[6%]" delay={1.35} float={0.8}>
        <div className="rounded-2xl bg-[#2a0712]/90 text-white px-4 py-3 w-48 shadow-2xl border border-white/10">
          <p className="text-[11px] text-white/60">Red alert acknowledged</p>
          <p className="text-[22px] font-extrabold leading-7">
            4 <span className="text-[13px] font-semibold text-white/70">min</span>
          </p>
        </div>
      </FloatCard>
    </>
  );
}

function PhoneMock({ delay }: { delay: number }) {
  return (
    <motion.div
      initial={{ opacity: 0, y: 60, rotate: 6 }}
      animate={{ opacity: 1, y: 0, rotate: 4 }}
      transition={{ type: "spring", stiffness: 90, damping: 16, delay }}
      className="absolute right-10 top-[8%] w-44"
    >
      <div className="cl-float" style={{ animationDuration: "7s" }}>
        <div className="rounded-[30px] bg-[#1b0610] p-2 shadow-[0_40px_60px_-24px_rgba(0,0,0,0.7)] border border-white/10">
          <div className="rounded-[24px] bg-gradient-to-b from-[#fff8f3] to-[#fde8d7] h-72 flex flex-col items-center pt-8 gap-3 text-[#2a0712]">
            <span className="relative w-16 h-16 rounded-full bg-[#6d102b] text-white flex items-center justify-center">
              <span className="absolute inset-0 rounded-full border-2 border-[#b83259] cl-pulse-ring" />
              <span className="absolute inset-0 rounded-full border-2 border-[#b83259] cl-pulse-ring" style={{ animationDelay: "1.2s" }} />
              <LogoMark size={30} />
            </span>
            <span className="text-[13px] font-bold">CareLine is calling</span>
            <span className="text-[11px] text-[#7a5560] -mt-2">Weekly check-in</span>
            <span className="mt-auto mb-6 flex gap-6">
              <span className="w-10 h-10 rounded-full bg-[#c62828] text-white flex items-center justify-center rotate-[135deg]">
                <Icon name="call" size={20} />
              </span>
              <span className="w-10 h-10 rounded-full bg-[#16a34a] text-white flex items-center justify-center cl-heartbeat">
                <Icon name="call" size={20} />
              </span>
            </span>
          </div>
        </div>
      </div>
    </motion.div>
  );
}

function AdminScene() {
  const rows = [
    { name: "Abakpa PHC", status: "Live", tone: "bg-[#dcfce7] text-[#166534]" },
    { name: "Bodija HC", status: "Live", tone: "bg-[#dcfce7] text-[#166534]" },
    { name: "Tudun Wada", status: "Pending", tone: "bg-[#fef3c7] text-[#92400e]" },
  ];
  return (
    <>
      <FloatCard className="left-8 right-24 top-[10%]" delay={0.6} float={0.2}>
        <div className={`${glass} p-4`}>
          <p className="text-[12px] font-semibold text-[#7a5560] mb-2">Facilities</p>
          <ul className="flex flex-col gap-2">
            {rows.map((r, i) => (
              <motion.li key={r.name} initial={{ opacity: 0, x: -10 }} animate={{ opacity: 1, x: 0 }} transition={{ delay: 0.9 + i * 0.12 }} className="flex items-center gap-2.5">
                <span className="w-8 h-8 rounded-lg bg-[#fde8d7] text-[#8f1d3d] flex items-center justify-center">
                  <Icon name="local_hospital" size={18} />
                </span>
                <span className="flex-1 text-[13px] font-semibold">{r.name}</span>
                <span className={`rounded-full px-2 py-0.5 text-[11px] font-semibold ${r.tone}`}>{r.status}</span>
              </motion.li>
            ))}
          </ul>
        </div>
      </FloatCard>
      <FloatCard className="right-8 top-[46%]" delay={1.1} float={1}>
        <div className="rounded-2xl bg-[#2a0712]/90 text-white px-4 py-3 w-52 shadow-2xl border border-white/10 flex items-center gap-3">
          <Icon name="link" size={22} />
          <span className="leading-tight">
            <span className="block text-[13px] font-bold">Audit chain intact</span>
            <span className="block text-[11px] text-white/60">every entry checks out</span>
          </span>
        </div>
      </FloatCard>
      <FloatCard className="left-10 bottom-[10%]" delay={1.3} float={0.6}>
        <div className={`${glass} px-4 py-3 w-56`}>
          <p className="text-[12px] font-semibold text-[#7a5560]">Service health</p>
          <div className="mt-2 flex items-end gap-1.5 h-12">
            {[60, 75, 68, 90, 82, 95, 88].map((h, i) => (
              <motion.span key={i} initial={{ height: 0 }} animate={{ height: `${h}%` }} transition={{ delay: 1.5 + i * 0.06, duration: 0.6, ease }} className="flex-1 rounded-full bg-gradient-to-t from-[#8f1d3d] to-[#e8899f]" />
            ))}
          </div>
        </div>
      </FloatCard>
    </>
  );
}

function RegisterScene() {
  const steps = [
    { icon: "edit_note", title: "Tell us about your facility", sub: "Name, address, contact" },
    { icon: "fact_check", title: "We check and approve", sub: "Usually within a day" },
    { icon: "support_agent", title: "Start calling mothers", sub: "Invite your nurses" },
  ];
  return (
    <div className="absolute inset-x-8 top-[8%] flex flex-col gap-3">
      {steps.map((s, i) => (
        <motion.div
          key={s.title}
          initial={{ opacity: 0, x: -24 }}
          animate={{ opacity: 1, x: 0 }}
          transition={{ type: "spring", stiffness: 140, damping: 18, delay: 0.7 + i * 0.18 }}
          className={`${glass} px-4 py-3 flex items-center gap-3 ${i === 1 ? "ml-8" : i === 2 ? "ml-16" : ""}`}
        >
          <span className="relative w-10 h-10 rounded-xl bg-[#6d102b] text-white flex items-center justify-center shrink-0">
            <Icon name={s.icon} size={20} />
            <span className="absolute -top-1.5 -right-1.5 w-5 h-5 rounded-full bg-[#f9c79b] text-[#4a0b20] text-[11px] font-bold flex items-center justify-center">{i + 1}</span>
          </span>
          <span className="leading-tight">
            <span className="block text-[13px] font-bold">{s.title}</span>
            <span className="block text-[11px] text-[#7a5560]">{s.sub}</span>
          </span>
        </motion.div>
      ))}
      <FloatCard className="right-0 top-[115%]" delay={1.4} float={0.5}>
        <div className="rounded-2xl bg-[#2a0712]/90 text-white px-4 py-3 w-56 shadow-2xl border border-white/10">
          <p className="text-[11px] text-white/60">Languages your mothers can use</p>
          <p className="mt-1 flex flex-wrap gap-1">
            {["Pidgin", "English", "Yoruba", "Hausa", "Igbo"].map((l) => (
              <span key={l} className="rounded-full bg-white/12 px-2 py-0.5 text-[11px]">
                {l}
              </span>
            ))}
          </p>
        </div>
      </FloatCard>
    </div>
  );
}

function MotherScene() {
  return (
    <>
      <motion.div
        initial={{ opacity: 0, scale: 0.8 }}
        animate={{ opacity: 1, scale: 1 }}
        transition={{ type: "spring", stiffness: 90, damping: 14, delay: 0.6 }}
        className="absolute left-1/2 top-[14%] -translate-x-1/2"
      >
        <div className="relative w-52 h-52 cl-breathe">
          <svg viewBox="0 0 200 200" className="absolute inset-0 -rotate-90" aria-hidden>
            <circle cx="100" cy="100" r="88" fill="none" stroke="rgba(255,255,255,0.14)" strokeWidth="12" />
            <motion.circle
              cx="100"
              cy="100"
              r="88"
              fill="none"
              stroke="#fde8d7"
              strokeWidth="12"
              strokeLinecap="round"
              initial={{ pathLength: 0 }}
              animate={{ pathLength: 0.8 }}
              transition={{ duration: 1.6, ease, delay: 0.9 }}
            />
          </svg>
          <div className="absolute inset-6 rounded-full bg-gradient-to-br from-[#fde8d7] to-[#f3b7c3] flex flex-col items-center justify-center text-[#4a0b20]">
            <i className="bi bi-heart-pulse-fill text-[34px] text-[#b83259] cl-heartbeat" aria-hidden />
            <span className="text-[26px] font-extrabold leading-7 mt-1">32</span>
            <span className="text-[11px] font-semibold">weeks</span>
          </div>
        </div>
      </motion.div>
      <FloatCard className="left-8 bottom-[12%]" delay={1.1} float={0.6}>
        <div className={`${glass} px-4 py-3 w-56 flex items-center gap-3`}>
          <span className="w-10 h-10 rounded-full bg-[#fde8d7] text-[#8f1d3d] flex items-center justify-center text-lg">
            <i className="bi bi-calendar-heart-fill" aria-hidden />
          </span>
          <span className="leading-tight">
            <span className="block text-[13px] font-bold">Next clinic visit</span>
            <span className="block text-[11px] text-[#7a5560]">Thursday, 10:00 AM</span>
          </span>
        </div>
      </FloatCard>
      <FloatCard className="right-8 bottom-[30%]" delay={1.3} float={1.2}>
        <div className="rounded-2xl bg-[#2a0712]/90 text-white px-4 py-3 w-48 shadow-2xl border border-white/10">
          <p className="flex items-center gap-2 text-[12px] font-semibold">
            <i className="bi bi-telephone-inbound-fill" aria-hidden /> Weekly call
          </p>
          <div className="mt-1.5">
            <Wave bars={14} tone="bg-[#f9c79b]" />
          </div>
        </div>
      </FloatCard>
    </>
  );
}
