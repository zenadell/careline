import Link from "next/link";
import { ThemeSwitch } from "@/components/theme/ThemeSwitch";
import { LogoMark } from "@/components/ui/Logo";

/** Shared sign-in backdrop: soft wine glow on the canvas, logo, theme switch. */
export function AuthFrame({ badge, children, footer }: { badge?: string; children: React.ReactNode; footer?: React.ReactNode }) {
  return (
    <main className="relative min-h-screen overflow-hidden bg-canvas flex flex-col items-center justify-center gap-5 px-5 py-section">
      <div aria-hidden className="pointer-events-none absolute -top-40 left-1/2 -translate-x-1/2 w-[46rem] h-[46rem] rounded-full bg-[radial-gradient(circle,rgba(143,29,61,0.16),transparent_62%)] cl-breathe" />
      <div className="absolute top-4 right-4">
        <ThemeSwitch />
      </div>
      <Link href="/" className="relative flex items-center gap-3 cl-fade-up">
        <span className="w-11 h-11 rounded-2xl cl-card-hero flex items-center justify-center shadow-[0_12px_24px_-12px_var(--color-glow)]">
          <LogoMark size={24} />
        </span>
        <span className="font-headline text-headline-lg text-primary">CareLine</span>
        {badge && <span className="rounded-full bg-soft-blush px-2.5 py-0.5 font-label text-label-sm text-on-soft-blush">{badge}</span>}
      </Link>
      <div className="relative w-full flex flex-col items-center cl-fade-up" style={{ animationDelay: "80ms" }}>
        {children}
      </div>
      {footer && <div className="relative text-body-sm text-text-secondary text-center max-w-sm flex flex-col gap-1.5">{footer}</div>}
    </main>
  );
}

export const AuthSkeleton = () => <div className="w-full max-w-sm h-80 rounded-[24px] bg-surface-card/70 border border-outline-variant animate-pulse" />;
