"use client";

import { motion } from "motion/react";
import { useId } from "react";
import { setTheme, useThemeChoice, type ThemeChoice } from "./theme";

const OPTIONS: { value: ThemeChoice; icon: string; label: string }[] = [
  { value: "light", icon: "bi-sun-fill", label: "Light" },
  { value: "system", icon: "bi-circle-half", label: "Auto (match my device)" },
  { value: "dark", icon: "bi-moon-stars-fill", label: "Dark" },
];

/** Light / Auto / Dark segmented switch with a spring-sliding thumb. */
export function ThemeSwitch({ className = "" }: { className?: string }) {
  const choice = useThemeChoice();
  const id = useId();
  return (
    <div role="radiogroup" aria-label="Colour theme" className={`relative inline-flex items-center gap-0.5 p-1 rounded-full bg-surface-subtle border border-outline-variant ${className}`}>
      {OPTIONS.map((o) => {
        const active = choice === o.value;
        return (
          <button
            key={o.value}
            type="button"
            role="radio"
            aria-checked={active}
            aria-label={o.label}
            title={o.label}
            onClick={(e) => setTheme(o.value, { x: e.clientX, y: e.clientY })}
            className={`relative w-8 h-8 rounded-full flex items-center justify-center text-[15px] transition-colors duration-surface-enter ${active ? "text-on-primary" : "text-text-secondary hover:text-primary"}`}
          >
            {active && <motion.span layoutId={`theme-thumb-${id}`} className="absolute inset-0 rounded-full bg-primary shadow-sm" transition={{ type: "spring", stiffness: 500, damping: 35 }} />}
            <motion.i key={active ? "on" : "off"} initial={active ? { rotate: -90, scale: 0.6 } : false} animate={{ rotate: 0, scale: 1 }} transition={{ type: "spring", stiffness: 300, damping: 18 }} className={`bi ${o.icon} relative`} aria-hidden="true" />
          </button>
        );
      })}
    </div>
  );
}
