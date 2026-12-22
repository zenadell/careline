"use client";

import Link from "next/link";
import { AnimatePresence, motion } from "motion/react";
import { useState, useSyncExternalStore } from "react";

/* Kicks are kept on this phone only (localStorage), one count per day. */
const keyFor = () => `careline-kicks-${new Date().toISOString().slice(0, 10)}`;
const EVENT = "careline-kicks";
const subscribe = (cb: () => void) => {
  window.addEventListener(EVENT, cb);
  window.addEventListener("storage", cb);
  return () => {
    window.removeEventListener(EVENT, cb);
    window.removeEventListener("storage", cb);
  };
};
const read = () => Number(localStorage.getItem(keyFor()) ?? 0);
const write = (n: number) => {
  localStorage.setItem(keyFor(), String(n));
  window.dispatchEvent(new Event(EVENT));
};

export function KickCounter({ compact = false }: { compact?: boolean }) {
  const kicks = useSyncExternalStore(subscribe, read, () => 0);
  const [hearts, setHearts] = useState<number[]>([]);

  const add = () => {
    write(kicks + 1);
    const id = Date.now();
    setHearts((h) => [...h, id]);
    setTimeout(() => setHearts((h) => h.filter((x) => x !== id)), 1100);
  };

  return (
    <div className="h-full bg-surface-card rounded-[28px] p-gutter-md lg:p-gutter-lg cl-soft-shadow border border-outline-variant/60 flex flex-col gap-3">
      <div className="flex items-center justify-between gap-2">
        <div>
          <h2 className="font-headline text-headline-sm text-on-surface">Baby kicks today</h2>
          {!compact && <p className="text-body-sm text-text-secondary">Tap each time you feel your baby move.</p>}
        </div>
        <span className="relative font-headline text-headline-lg text-primary tabular-nums" aria-live="polite">
          <AnimatePresence mode="popLayout" initial={false}>
            <motion.span key={kicks} className="inline-block" initial={{ y: 16, opacity: 0, filter: "blur(4px)" }} animate={{ y: 0, opacity: 1, filter: "blur(0px)" }} exit={{ y: -16, opacity: 0 }} transition={{ type: "spring", stiffness: 400, damping: 26 }}>
              {kicks}
            </motion.span>
          </AnimatePresence>
        </span>
      </div>
      <div className="flex items-center gap-2">
        <motion.button type="button" onClick={add} whileTap={{ scale: 0.95 }} whileHover={{ scale: 1.02 }} className="relative flex-1 min-h-12 rounded-full bg-primary text-on-primary font-label text-label-lg flex items-center justify-center gap-2 hover:bg-secondary-berry transition-colors">
          <i className="bi bi-heart-pulse-fill" aria-hidden="true" /> Baby moved
          <AnimatePresence>
            {hearts.map((h) => (
              <motion.i
                key={h}
                aria-hidden="true"
                className="bi bi-heart-fill absolute text-primary pointer-events-none"
                initial={{ y: 0, opacity: 1, scale: 0.6 }}
                animate={{ y: -60, opacity: 0, scale: 1.4, x: (h % 40) - 20 }}
                exit={{ opacity: 0 }}
                transition={{ duration: 1, ease: [0.2, 0, 0, 1] }}
              />
            ))}
          </AnimatePresence>
        </motion.button>
        {kicks > 0 && (
          <button type="button" onClick={() => write(0)} className="min-h-12 px-4 rounded-full border border-outline-variant text-text-secondary font-label text-label-md hover:bg-rose-soft">
            Reset
          </button>
        )}
      </div>
      <p className="text-body-sm text-text-secondary">
        If your baby is moving less than usual,{" "}
        <Link href="/mother/support" className="text-primary font-semibold underline underline-offset-2">
          contact your clinic today
        </Link>
        .
      </p>
    </div>
  );
}
