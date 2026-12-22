"use client";

import Link from "next/link";
import { AnimatePresence, motion } from "motion/react";
import { useEffect, useState } from "react";
import { LogoMark } from "@/components/ui/Logo";
import { Reveal } from "@/components/motion/Motion";
import { SleepingBaby } from "./SleepingBaby";

const BARS = [0.35, 0.65, 1, 0.7, 0.45, 0.85, 0.55, 0.3, 0.6, 0.9, 0.5];
const PROMPTS = [
  "Good morning, Amina. How are you feeling today?",
  "Have you been able to take your medicine today?",
  "Have you noticed any headache or blurred vision today?",
  "Is your baby moving as much as usual?",
];

export function ActiveCall({ hospital }: { hospital: string }) {
  const [seconds, setSeconds] = useState(0);
  const [muted, setMuted] = useState(false);
  const [speaker, setSpeaker] = useState(true);
  const [keypad, setKeypad] = useState(false);

  useEffect(() => {
    const t = setInterval(() => setSeconds((s) => s + 1), 1000);
    return () => clearInterval(t);
  }, []);
  const clock = `${String(Math.floor(seconds / 60)).padStart(2, "0")}:${String(seconds % 60).padStart(2, "0")}`;
  const prompt = PROMPTS[Math.floor(seconds / 8) % PROMPTS.length];

  const control = (label: string, icon: string, on: boolean, toggle: () => void) => (
    <button type="button" aria-pressed={on} onClick={toggle} className="flex flex-col items-center gap-1.5 p-2 rounded-[20px]">
      <motion.span whileHover={{ y: -3 }} whileTap={{ scale: 0.9 }} className={`w-14 h-14 rounded-full flex items-center justify-center text-xl transition-colors duration-surface-enter ${on ? "bg-primary text-on-primary" : "bg-surface-card cl-soft-shadow text-on-surface border border-outline-variant/60"}`}>
        <i className={`bi bi-${icon}`} aria-hidden="true" />
      </motion.span>
      <span className={`font-label text-label-sm ${on ? "text-primary" : "text-on-surface"}`}>{label}</span>
    </button>
  );

  return (
    <div className="relative min-h-screen bg-cream overflow-hidden">
      <div aria-hidden="true" className="pointer-events-none absolute -top-32 -right-24 w-[28rem] h-[28rem] rounded-full bg-rose/30 blur-3xl cl-breathe" />
      <div aria-hidden="true" className="pointer-events-none absolute bottom-0 -left-32 w-[26rem] h-[26rem] rounded-full bg-peach/30 blur-3xl cl-breathe" />
      <main className="relative min-h-screen max-w-[430px] lg:max-w-5xl mx-auto px-gutter-lg py-gutter-xl flex flex-col justify-between items-center text-center lg:grid lg:grid-cols-2 lg:grid-rows-[auto_1fr] lg:gap-gutter-xl lg:items-start lg:py-section">
        <Reveal className="flex flex-col items-center gap-2 lg:col-span-2 lg:flex-row lg:justify-between lg:w-full">
          <div className="flex items-center gap-2">
            <div className="w-9 h-9 rounded-full bg-primary text-on-primary flex items-center justify-center">
              <LogoMark size={18} />
            </div>
            <span className="font-headline text-headline-sm text-primary">CareLine Voice Assistant</span>
          </div>
          <div className="inline-flex items-center gap-2 px-3 py-1 rounded-full bg-surface-card cl-soft-shadow text-on-surface" role="timer" aria-label="Call duration">
            <span className="w-2 h-2 rounded-full bg-success cl-heartbeat" />
            <span className="font-mono text-mono-md tabular-nums">{clock} • Connected</span>
          </div>
        </Reveal>

        <Reveal delay={0.08} className="flex flex-col items-center gap-6 w-full lg:row-start-2">
          <div className="w-full py-gutter-lg px-4 rounded-[32px] bg-gradient-to-b from-rose-soft to-peach-soft cl-soft-shadow border border-outline-variant/60 flex flex-col items-center gap-4">
            <SleepingBaby className="w-28 h-28" />
            <div className="flex items-center justify-center gap-1.5 h-14" aria-hidden="true">
              {BARS.map((h, i) => (
                <motion.span
                  key={i}
                  className={`w-1.5 rounded-full ${i % 3 === 0 ? "bg-primary" : i % 3 === 1 ? "bg-berry-accent" : "bg-peach"}`}
                  style={{ height: "100%" }}
                  animate={muted ? { scaleY: 0.15 } : { scaleY: [h * 0.4, h, h * 0.55, h * 0.9, h * 0.4] }}
                  transition={muted ? { duration: 0.3 } : { duration: 1.4 + (i % 4) * 0.2, repeat: Infinity, ease: "easeInOut" }}
                />
              ))}
            </div>
            <div className="min-h-14 flex items-center" aria-live="polite">
              <AnimatePresence mode="wait">
                <motion.p key={prompt} initial={{ opacity: 0, y: 8, filter: "blur(4px)" }} animate={{ opacity: 1, y: 0, filter: "blur(0px)" }} exit={{ opacity: 0, y: -8 }} transition={{ duration: 0.4 }} className="font-label text-label-lg text-dark-wine">
                  “{prompt}”
                </motion.p>
              </AnimatePresence>
            </div>
          </div>
          <div className="p-gutter-md rounded-[24px] bg-surface-card cl-soft-shadow border border-outline-variant/60 text-left w-full flex gap-3">
            <i className="bi bi-shield-check text-primary text-xl" aria-hidden="true" />
            <div className="flex flex-col gap-1">
              <div className="font-label text-label-md text-primary">Automated healthcare check-in</div>
              <p className="text-body-sm text-text-secondary">You are speaking with CareLine&apos;s automated follow-up assistant for {hospital}. Speak naturally in English or Yoruba — your nurse will review your answers.</p>
            </div>
          </div>
        </Reveal>

        <Reveal delay={0.16} className="w-full flex flex-col items-center gap-6 pb-4 lg:row-start-2 lg:col-start-2 lg:justify-center lg:self-stretch lg:gap-gutter-xl lg:bg-surface-card lg:cl-soft-shadow lg:rounded-[32px] lg:p-gutter-xl lg:border lg:border-outline-variant/60">
          <div className="grid grid-cols-3 gap-gutter-md w-full max-w-[280px]">
            {control("Mute", muted ? "mic-mute-fill" : "mic-fill", muted, () => setMuted((v) => !v))}
            {control("Speaker", "volume-up-fill", speaker, () => setSpeaker((v) => !v))}
            {control("Keypad", "grid-3x3-gap-fill", keypad, () => setKeypad((v) => !v))}
          </div>
          <AnimatePresence>
            {keypad && (
              <motion.div initial={{ opacity: 0, height: 0 }} animate={{ opacity: 1, height: "auto" }} exit={{ opacity: 0, height: 0 }} className="grid grid-cols-3 gap-2 w-full max-w-[240px] overflow-hidden" role="group" aria-label="Keypad">
                {["1", "2", "3", "4", "5", "6", "7", "8", "9", "*", "0", "#"].map((k) => (
                  <motion.button whileTap={{ scale: 0.9 }} key={k} type="button" className="min-h-12 rounded-full bg-surface-card cl-soft-shadow border border-outline-variant/60 font-mono text-mono-md hover:bg-rose-soft">
                    {k}
                  </motion.button>
                ))}
              </motion.div>
            )}
          </AnimatePresence>
          <Link href="/mother" aria-label="End call" className="w-[72px] h-[72px] rounded-full bg-critical text-on-critical text-3xl flex items-center justify-center shadow-md transition-transform duration-surface-enter hover:scale-105">
            <i className="bi bi-telephone-x-fill" aria-hidden="true" />
          </Link>
        </Reveal>
      </main>
    </div>
  );
}
