"use client";

import { AnimatePresence, motion } from "motion/react";
import { useState } from "react";
import { Reveal } from "@/components/motion/Motion";
import { aFruit } from "@/lib/content/babyWeeks";
import type { BabyWeek } from "@/lib/types";
import { BabyOrb } from "./BabyOrb";
import { CallbackButton } from "./CallbackButton";
import { Content, IconBadge } from "./MobileFrame";

const slide = {
  enter: (dir: number) => ({ x: dir * 40, opacity: 0, filter: "blur(6px)" }),
  center: { x: 0, opacity: 1, filter: "blur(0px)" },
  exit: (dir: number) => ({ x: dir * -40, opacity: 0, filter: "blur(6px)" }),
};
const spring = { type: "spring", stiffness: 320, damping: 30 } as const;

export function BabyWeekExplorer({ weeks, currentWeek }: { weeks: BabyWeek[]; currentWeek: number }) {
  // (avoids Array.findLastIndex, which older iPhones lack)
  const startIndex = Math.max(0, weeks.reduce((best, w, n) => (w.week <= currentWeek ? n : best), 0));
  const [[i, dir], setState] = useState<[number, number]>([startIndex, 0]);
  const go = (n: number) => setState([n, n > i ? 1 : -1]);
  const w = weeks[i];
  const isNow = i === startIndex;

  const tiles = [
    { icon: "rulers", tone: "rose" as const, title: "Baby size today", body: `About the size of ${aFruit(w.fruit)} — ${w.length} long and ${w.weight}.` },
    { icon: "balloon-heart-fill", tone: "peach" as const, title: "What baby is doing", body: w.baby },
    { icon: "person-standing-dress", tone: "lilac" as const, title: "How you may feel", body: w.mom },
    { icon: "lightbulb-fill", tone: "sky" as const, title: "Gentle weekly tip", body: w.tip },
  ];

  return (
    <Content className="flex flex-col gap-gutter-md lg:gap-gutter-lg">
      <Reveal as="header" className="flex items-center justify-between gap-3 pt-gutter-sm">
        <div>
          <h1 className="font-headline text-headline-lg lg:text-display-lg text-dark-wine">Baby&apos;s growth</h1>
          <p className="text-body-md text-text-secondary">Explore your pregnancy week by week</p>
        </div>
        <AnimatePresence>
          {!isNow && (
            <motion.button initial={{ opacity: 0, scale: 0.9 }} animate={{ opacity: 1, scale: 1 }} exit={{ opacity: 0, scale: 0.9 }} type="button" onClick={() => go(startIndex)} className="px-4 py-2 rounded-full bg-surface-card text-primary font-label text-label-md cl-soft-shadow flex items-center gap-1.5">
              <i className="bi bi-geo-alt-fill" aria-hidden="true" /> This week
            </motion.button>
          )}
        </AnimatePresence>
      </Reveal>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-gutter-md lg:gap-gutter-lg items-center">
        <Reveal delay={0.06} as="section" className="relative overflow-hidden rounded-[32px] bg-gradient-to-b from-rose-soft via-peach-soft to-surface-card p-gutter-lg lg:p-section flex flex-col items-center gap-gutter-md cl-soft-shadow border border-outline-variant/60">
          <BabyOrb size="md" />
          <div className="w-full flex items-center justify-between gap-gutter-md">
            <motion.button whileTap={{ scale: 0.9 }} whileHover={{ scale: 1.06 }} type="button" aria-label="Previous week" disabled={i === 0} onClick={() => go(i - 1)} className="w-14 h-14 rounded-full bg-surface-card text-primary text-2xl flex items-center justify-center cl-soft-shadow disabled:opacity-40">
              <i className="bi bi-dash-lg" aria-hidden="true" />
            </motion.button>
            <div className="text-center overflow-hidden" aria-live="polite">
              <div className="font-label text-label-md text-text-secondary">{isNow ? "You are here" : "Pregnancy week"}</div>
              <AnimatePresence mode="popLayout" custom={dir} initial={false}>
                <motion.div key={w.week} custom={dir} variants={slide} initial="enter" animate="center" exit="exit" transition={spring} className="font-headline font-extrabold text-[72px] leading-none text-dark-wine tabular-nums">
                  {w.week}
                </motion.div>
              </AnimatePresence>
            </div>
            <motion.button whileTap={{ scale: 0.9 }} whileHover={{ scale: 1.06 }} type="button" aria-label="Next week" disabled={i === weeks.length - 1} onClick={() => go(i + 1)} className="w-14 h-14 rounded-full bg-surface-card text-primary text-2xl flex items-center justify-center cl-soft-shadow disabled:opacity-40">
              <i className="bi bi-plus-lg" aria-hidden="true" />
            </motion.button>
          </div>
          <AnimatePresence mode="wait" initial={false}>
            <motion.span key={w.fruit + w.week} initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: -8 }} transition={{ duration: 0.25 }} className="px-gutter-md py-2 rounded-full bg-peach text-on-peach font-label text-label-lg inline-flex items-center gap-2">
              <i className="bi bi-basket2-fill" aria-hidden="true" /> Size of {aFruit(w.fruit)}
            </motion.span>
          </AnimatePresence>
          {/* week scrubber */}
          <div className="w-full flex items-center gap-1" aria-hidden="true">
            {weeks.map((x, n) => (
              <button key={x.week} type="button" tabIndex={-1} onClick={() => go(n)} className="relative flex-1 h-1.5 rounded-full bg-surface-card/70">
                {n <= i && <motion.span layout className="absolute inset-0 rounded-full bg-primary" initial={false} transition={spring} />}
              </button>
            ))}
          </div>
        </Reveal>

        <div className="flex flex-col gap-gutter-md">
          <AnimatePresence mode="wait" custom={dir} initial={false}>
            <motion.div key={w.week} custom={dir} variants={slide} initial="enter" animate="center" exit="exit" transition={spring} className="flex flex-col gap-gutter-md">
              <div className="grid grid-cols-3 bg-surface-card rounded-[24px] cl-soft-shadow border border-outline-variant/60 divide-x divide-outline-variant">
                {[
                  ["Length", w.length],
                  ["Weight", w.weight],
                  ["Trimester", w.week < 13 ? "1st" : w.week < 28 ? "2nd" : "3rd"],
                ].map(([l, v]) => (
                  <div key={l} className="py-gutter-md text-center">
                    <div className="font-label text-label-sm text-text-secondary">{l}</div>
                    <div className="font-headline text-headline-md text-dark-wine tabular-nums">{v}</div>
                  </div>
                ))}
              </div>
              <div className="grid grid-cols-2 gap-3">
                {tiles.map((t, n) => (
                  <motion.article
                    key={t.title}
                    initial={{ opacity: 0, y: 14 }}
                    animate={{ opacity: 1, y: 0 }}
                    whileHover={{ y: -4 }}
                    transition={{ ...spring, delay: n * 0.05 }}
                    className="bg-surface-card rounded-[24px] p-gutter-md flex flex-col gap-2 cl-soft-shadow border border-outline-variant/60"
                  >
                    <IconBadge icon={t.icon} tone={t.tone} />
                    <h2 className="font-headline text-headline-sm text-dark-wine">{t.title}</h2>
                    <p className="text-body-sm text-on-surface">{t.body}</p>
                  </motion.article>
                ))}
              </div>
            </motion.div>
          </AnimatePresence>
          <CallbackButton variant="primary" />
          <p className="text-body-sm text-text-secondary text-center">General information only. Your nurse or doctor knows what is right for you and your baby.</p>
        </div>
      </div>
    </Content>
  );
}
