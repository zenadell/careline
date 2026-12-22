"use client";

import { AnimatePresence, motion } from "motion/react";
import { useState } from "react";
import type { MotherHistoryItem } from "@/lib/types";
import { IconBadge } from "./MobileFrame";

const FILTERS = [
  { key: "all", label: "All" },
  { key: "completed", label: "Completed" },
  { key: "missed", label: "Missed" },
  { key: "reminder", label: "Reminders" },
] as const;

const look: Record<MotherHistoryItem["kind"], { icon: string; tone: "critical" | "rose" | "warning" | "success"; chip: string; dot: string }> = {
  notified: { icon: "person-heart", tone: "critical", chip: "bg-critical-container text-on-critical-container", dot: "bg-critical" },
  reminder: { icon: "calendar-check", tone: "rose", chip: "bg-rose-soft text-on-soft-blush", dot: "bg-berry-accent" },
  missed: { icon: "telephone-x", tone: "warning", chip: "bg-warning-container text-on-warning-container", dot: "bg-warning" },
  completed: { icon: "chat-heart-fill", tone: "success", chip: "bg-success-container text-on-success-container", dot: "bg-success" },
};

export function HistoryList({ items }: { items: MotherHistoryItem[] }) {
  const [filter, setFilter] = useState<(typeof FILTERS)[number]["key"]>("all");
  // A call where a nurse was notified still counts as a completed call.
  const shown = items.filter((i) => filter === "all" || i.kind === filter || (filter === "completed" && i.kind === "notified"));

  return (
    <>
      <div role="group" aria-label="Filter history" className="self-start flex items-center gap-1 overflow-x-auto p-1 rounded-full bg-surface-card cl-soft-shadow border border-outline-variant/60 max-w-full">
        {FILTERS.map((f) => {
          const active = filter === f.key;
          return (
            <button key={f.key} type="button" aria-pressed={active} onClick={() => setFilter(f.key)} className={`relative min-h-10 px-gutter-md rounded-full font-label text-label-lg shrink-0 transition-colors duration-surface-enter ${active ? "text-on-primary" : "text-on-surface hover:text-primary"}`}>
              {active && <motion.span layoutId="history-filter" className="absolute inset-0 rounded-full bg-primary" transition={{ type: "spring", stiffness: 420, damping: 34 }} />}
              <span className="relative">{f.label}</span>
            </button>
          );
        })}
      </div>

      <motion.ol layout className="grid grid-cols-1 lg:grid-cols-2 gap-gutter-md">
        <AnimatePresence mode="popLayout">
          {shown.map((i, n) => {
            const l = look[i.kind];
            return (
              <motion.li
                layout
                key={i.id}
                initial={{ opacity: 0, y: 18, filter: "blur(6px)" }}
                animate={{ opacity: 1, y: 0, filter: "blur(0px)" }}
                exit={{ opacity: 0, scale: 0.96 }}
                whileHover={{ y: -4 }}
                transition={{ type: "spring", stiffness: 300, damping: 28, delay: n * 0.05 }}
                className={`bg-surface-card rounded-[28px] p-gutter-md lg:p-gutter-lg flex gap-gutter-md cl-soft-shadow border border-outline-variant/60 ${i.kind === "notified" ? "ring-2 ring-critical/25" : ""}`}
              >
                <IconBadge icon={l.icon} tone={l.tone} size="lg" />
                <div className="flex flex-col gap-1.5 min-w-0">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className={`inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full font-label text-label-sm ${l.chip}`}>
                      <span className={`w-1.5 h-1.5 rounded-full ${l.dot}`} aria-hidden="true" />
                      {i.badge.label}
                    </span>
                    <span className="font-mono text-mono-sm text-text-secondary">{i.when}</span>
                  </div>
                  <h2 className="font-headline text-headline-sm text-dark-wine">{i.title}</h2>
                  <p className="text-body-md text-on-surface">{i.body}</p>
                </div>
              </motion.li>
            );
          })}
        </AnimatePresence>
      </motion.ol>
      {shown.length === 0 && (
        <div className="flex flex-col items-center gap-2 py-section text-center">
          <IconBadge icon="flower1" size="lg" />
          <p className="text-body-lg text-text-secondary">Nothing here yet.</p>
        </div>
      )}
    </>
  );
}
