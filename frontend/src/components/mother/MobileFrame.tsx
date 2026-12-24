import Link from "next/link";
import { HoverCard, Reveal } from "@/components/motion/Motion";
import { ThemeSwitch } from "@/components/theme/ThemeSwitch";
import { LogoMark } from "@/components/ui/Logo";
import { AccountMenu } from "./AccountMenu";
import { BottomNav } from "./BottomNav";
import { RingWatcher } from "./RingWatcher";
import { TopNav } from "./TopNav";

/**
 * Warm, responsive shell for the mother portal.
 * Phones: single column with a floating bottom tab bar.
 * Laptops (lg+): pill top navigation and a wide multi-column layout.
 */
export function MobileFrame({ children }: { children: React.ReactNode }) {
  return (
    <div className="relative min-h-screen bg-cream flex flex-col pb-[calc(9rem+env(safe-area-inset-bottom))] lg:pb-0 overflow-x-clip transition-colors duration-surface-enter">
      <div aria-hidden="true" className="pointer-events-none absolute -top-32 -right-24 w-[28rem] h-[28rem] rounded-full bg-rose/30 blur-3xl cl-breathe" />
      <div aria-hidden="true" className="pointer-events-none absolute top-[40%] -left-32 w-[26rem] h-[26rem] rounded-full bg-peach/25 blur-3xl cl-breathe" style={{ animationDelay: "2s" }} />
      <RingWatcher />
      <TopNav />
      {/* Phones: slim bar with the logo, theme and account menu (sign out lives there). */}
      <header className="lg:hidden relative z-30 flex items-center justify-between gap-3 px-gutter-md pt-[max(0.75rem,env(safe-area-inset-top))] pb-1 cl-fade-up">
        <Link href="/mother" className="flex items-center gap-2">
          <span className="w-9 h-9 rounded-full bg-primary text-on-primary flex items-center justify-center">
            <LogoMark size={20} />
          </span>
          <span className="font-headline text-headline-sm text-primary">CareLine</span>
        </Link>
        <div className="flex items-center gap-2">
          <ThemeSwitch />
          <AccountMenu />
        </div>
      </header>
      <div className="relative flex-1 flex flex-col">{children}</div>
      <BottomNav />
      <footer className="hidden lg:block relative mt-auto">
        <div className="max-w-6xl mx-auto px-gutter-xl py-gutter-lg flex items-center justify-between text-body-sm text-text-secondary">
          <span className="flex items-center gap-2">
            <i className="bi bi-heart-fill text-primary" aria-hidden="true" /> CareLine supports your care team — it does not replace advice from your nurse or doctor.
          </span>
          <Link href="/" className="text-primary hover:underline">
            Switch portal
          </Link>
        </div>
      </footer>
    </div>
  );
}

/** Page title area with an icon medallion. */
export function MobileHeader({ title, subtitle, right, icon }: { title: string; subtitle?: string; right?: React.ReactNode; icon?: string }) {
  return (
    <Reveal as="header" className="max-w-6xl w-full mx-auto px-gutter-md lg:px-gutter-xl pt-gutter-lg lg:pt-gutter-md flex items-center justify-between gap-3">
      <div className="flex items-center gap-3">
        {icon && <IconBadge icon={icon} size="lg" />}
        <div>
          <h1 className="font-headline text-headline-lg lg:text-display-lg text-dark-wine">{title}</h1>
          {subtitle && <p className="text-body-md text-text-secondary">{subtitle}</p>}
        </div>
      </div>
      {right}
    </Reveal>
  );
}

/** Content column: narrow on phones, wide on desktop. */
export function Content({ children, className = "" }: { children: React.ReactNode; className?: string }) {
  return <main className={`flex-1 w-full max-w-6xl mx-auto p-gutter-md lg:px-gutter-xl lg:py-gutter-lg ${className}`}>{children}</main>;
}

/** Rounded card that rises in and lifts on hover. `delay` in seconds. */
export function SoftCard({ children, className = "", delay = 0, as = "article" }: { children: React.ReactNode; className?: string; delay?: number; as?: "article" | "section" | "div" | "li" }) {
  return (
    <HoverCard as={as} delay={delay} className={`bg-surface-card rounded-[28px] p-gutter-md lg:p-gutter-lg cl-soft-shadow border border-outline-variant/60 ${className}`}>
      {children}
    </HoverCard>
  );
}

const badgeTone = {
  rose: "bg-rose-soft text-primary",
  peach: "bg-peach-soft text-on-peach dark:text-peach",
  lilac: "bg-lilac-soft text-[#7c5cc4] dark:text-[#c4b0f0]",
  sky: "bg-sky-soft text-[#3f6fc0] dark:text-[#a9c4f0]",
  critical: "bg-critical-container text-critical",
  success: "bg-success-container text-success",
  warning: "bg-warning-container text-warning",
  glass: "bg-white/15 text-on-primary",
} as const;

/** Round icon medallion (Bootstrap Icons). */
export function IconBadge({ icon, tone = "rose", size = "md", className = "" }: { icon: string; tone?: keyof typeof badgeTone; size?: "sm" | "md" | "lg"; className?: string }) {
  const s = { sm: "w-9 h-9 text-base", md: "w-12 h-12 text-xl", lg: "w-14 h-14 text-2xl" }[size];
  return (
    <span aria-hidden="true" className={`${s} rounded-full flex items-center justify-center shrink-0 ${badgeTone[tone]} ${className}`}>
      <i className={`bi bi-${icon}`} />
    </span>
  );
}
