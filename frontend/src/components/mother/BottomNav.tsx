"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { motion } from "motion/react";
import { motherNav } from "./nav";

/** Phone-only floating tab bar; the active pill glides between tabs. */
export function BottomNav() {
  const pathname = usePathname();
  return (
    <>
      {/* soft fade so page content dissolves under the bar instead of clashing with it */}
      <div aria-hidden="true" className="lg:hidden pointer-events-none fixed inset-x-0 bottom-0 z-20 h-32 bg-gradient-to-t from-cream via-cream/85 to-transparent" />
      <motion.nav
        aria-label="Patient navigation"
        initial={{ y: 80, opacity: 0 }}
        animate={{ y: 0, opacity: 1 }}
        transition={{ type: "spring", stiffness: 260, damping: 26, delay: 0.2 }}
        className="lg:hidden fixed bottom-[max(0.75rem,env(safe-area-inset-bottom))] inset-x-3 z-30"
      >
        <div className="max-w-md mx-auto bg-surface-card rounded-[28px] cl-soft-shadow border border-outline-variant p-1.5 grid grid-cols-5 gap-1">
          {motherNav.map((i) => {
            const active = pathname === i.href;
            return (
              <Link
                key={i.href}
                href={i.href}
                aria-current={active ? "page" : undefined}
                className={`relative flex flex-col items-center justify-center gap-1 min-h-14 px-1 rounded-[22px] transition-colors duration-surface-enter ${active ? "text-on-primary" : "text-text-secondary hover:text-primary"}`}
              >
                {active && <motion.span layoutId="mother-tab" className="absolute inset-0 rounded-[22px] bg-primary" transition={{ type: "spring", stiffness: 420, damping: 34 }} />}
                <i className={`bi bi-${i.icon} relative text-[19px] leading-none`} aria-hidden="true" />
                <span className="relative font-label text-[11px] leading-none whitespace-nowrap">{i.label}</span>
              </Link>
            );
          })}
        </div>
      </motion.nav>
    </>
  );
}
