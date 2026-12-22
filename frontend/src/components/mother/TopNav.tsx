"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { motion } from "motion/react";
import { LogoMark } from "@/components/ui/Logo";
import { ThemeSwitch } from "@/components/theme/ThemeSwitch";
import { motherNav } from "./nav";

/** Desktop-only top navigation (phones use the floating bottom bar). */
export function TopNav() {
  const pathname = usePathname();
  return (
    <motion.header initial={{ y: -24, opacity: 0 }} animate={{ y: 0, opacity: 1 }} transition={{ type: "spring", stiffness: 260, damping: 28 }} className="hidden lg:block sticky top-0 z-30 bg-cream/80 backdrop-blur-md">
      <div className="max-w-6xl mx-auto px-gutter-xl h-20 flex items-center justify-between gap-gutter-lg">
        <Link href="/mother" className="flex items-center gap-gutter-sm">
          <span className="w-10 h-10 rounded-full bg-primary text-on-primary flex items-center justify-center">
            <LogoMark />
          </span>
          <span>
            <span className="block font-headline text-headline-sm text-primary leading-tight">CareLine</span>
            <span className="block font-label text-label-sm text-text-secondary">Mother</span>
          </span>
        </Link>
        <nav aria-label="Patient navigation" className="flex items-center gap-1 bg-surface-card rounded-full p-1.5 cl-soft-shadow border border-outline-variant">
          {motherNav.map((i) => {
            const active = pathname === i.href;
            return (
              <Link key={i.href} href={i.href} aria-current={active ? "page" : undefined} className={`relative flex items-center gap-2 px-4 py-2 rounded-full font-label text-label-lg transition-colors duration-surface-enter ${active ? "text-on-primary" : "text-on-surface hover:text-primary"}`}>
                {active && <motion.span layoutId="mother-top-tab" className="absolute inset-0 rounded-full bg-primary" transition={{ type: "spring", stiffness: 420, damping: 34 }} />}
                <i className={`bi bi-${i.icon} relative`} aria-hidden="true" />
                <span className="relative">{i.label}</span>
              </Link>
            );
          })}
        </nav>
        <div className="flex items-center gap-3">
          <ThemeSwitch />
          <Link href="/mother/my-info" aria-label="My information" className="w-10 h-10 rounded-full bg-peach text-on-peach flex items-center justify-center font-label text-label-md cl-soft-shadow">
            AB
          </Link>
        </div>
      </div>
    </motion.header>
  );
}
