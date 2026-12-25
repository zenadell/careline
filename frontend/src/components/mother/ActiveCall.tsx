"use client";

import Link from "next/link";
import { motion } from "motion/react";
import { useEffect, useRef, useState } from "react";
import { LogoMark } from "@/components/ui/Logo";
import { Reveal } from "@/components/motion/Motion";
import { answerCall, callForHelp, tellClinicItFailed } from "@/lib/api/actions";
import { ShareWhere } from "./ShareWhere";
import { SleepingBaby } from "./SleepingBaby";
import { useCareLineCall } from "./useCareLineCall";

const END = "w-14 h-14 rounded-full bg-critical text-on-critical text-xl flex items-center justify-center shadow-md transition-transform duration-surface-enter hover:scale-105";
const BARS = [0.35, 0.65, 1, 0.7, 0.45, 0.85, 0.55, 0.3, 0.6, 0.9, 0.5];

/** The calls that can be taken in this app. */
const KINDS = {
  nurse: {
    join: () => answerCall("mother"),
    label: "Your nurse is calling",
    about: "",
    ended: "The call has ended. You can ask your nurse for another call at any time.",
  },
  checkin: {
    join: () => answerCall("mother"),
    label: "Automated healthcare check-in",
    about: "Speak naturally in your own language. If something is wrong, just say it: CareLine finds you the nearest hospital and calls your family if you cannot go.",
    ended: "The call has ended. Your clinic can see what you told CareLine.",
  },
  help: {
    join: callForHelp,
    label: "CareLine emergency line",
    about: "Say what is happening and where you are. If you are in danger, CareLine stays on the line until a nurse or your family has you.",
    ended: "The call has ended. If anything gets worse, press \"I need help now\" again.",
  },
  clinic: {
    join: callForHelp,
    label: "Your call to the clinic",
    about: "Say what you need. If something is wrong, CareLine calls your nurses.",
    ended: "The call has ended. You can call your clinic again at any time.",
  },
  family: {
    join: () => answerCall("family"),
    label: "CareLine is calling for help",
    about: "She needs somebody to bring her to a hospital. CareLine tells you where she is and where to take her.",
    ended: "The call has ended. Her nurses can see what you said.",
  },
} as const;

/** `onEnd`: instead of going back to her home page. */
export function ActiveCall({ hospital, kind = "checkin", onEnd }: { hospital: string; kind?: keyof typeof KINDS; onEnd?: () => void }) {
  const k = KINDS[kind];
  const { state, error, other, lines, muted, silent, toggleMute, hangUp } = useCareLineCall(k.join);
  const talking = state === "talking";
  const over = state === "ended" || state === "error";
  const nurse = other === "nurse" || kind === "nurse"; // a person, and not the AI
  const [seconds, setSeconds] = useState(0);
  const sheCalls = kind === "help" || kind === "clinic";
  const [told, setTold] = useState<boolean | null>(null); // her call did not start: does her clinic know?
  const captions = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!talking) return;
    const t = setInterval(() => setSeconds((s) => s + 1), 1000);
    return () => clearInterval(t);
  }, [talking]);
  useEffect(() => {
    if (state === "error" && sheCalls) tellClinicItFailed().then(() => setTold(true), () => setTold(false));
  }, [state, sheCalls]);
  useEffect(() => {
    captions.current?.scrollTo({ top: captions.current.scrollHeight });
  }, [lines]);
  const clock = `${String(Math.floor(seconds / 60)).padStart(2, "0")}:${String(seconds % 60).padStart(2, "0")}`;
  const status = { connecting: "Connecting…", ringing: "Ringing", talking: "Connected", ended: "Call ended", error: "Not connected" }[state];
  const message =
    state === "error" ? error
    : state === "ended" ? (nurse ? KINDS.nurse.ended : k.ended)
    : state === "ringing" ? `It is ringing at ${hospital}. Stay on the line: if no nurse picks up, CareLine talks to you.`
    : nurse ? "Connecting you to your nurse…" : "Connecting you. This takes a few seconds…";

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
            <span className="font-headline text-headline-sm text-primary">{nurse ? "CareLine" : "CareLine Voice Assistant"}</span>
          </div>
          <div className="inline-flex items-center gap-2 px-3 py-1 rounded-full bg-surface-card cl-soft-shadow text-on-surface" role="timer" aria-label="Call duration">
            <span className={`w-2 h-2 rounded-full ${talking ? "bg-success cl-heartbeat" : "bg-outline"}`} />
            <span className="font-mono text-mono-md tabular-nums">{clock} • {status}</span>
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
                  animate={!talking || muted ? { scaleY: 0.15 } : { scaleY: [h * 0.4, h, h * 0.55, h * 0.9, h * 0.4] }}
                  transition={!talking || muted ? { duration: 0.3 } : { duration: 1.4 + (i % 4) * 0.2, repeat: Infinity, ease: "easeInOut" }}
                />
              ))}
            </div>
            {talking && silent && (
              <p role="alert" className="px-gutter-md py-2 rounded-full bg-primary text-on-primary font-label text-label-lg">
                Touch the screen to hear the call
              </p>
            )}
            {(over || lines.length === 0) && (
              <p role="status" className="min-h-14 flex items-center font-label text-label-lg text-dark-wine">
                {talking ? (nurse ? "Your nurse is on the line. Please speak." : "CareLine is about to speak…") : message}
              </p>
            )}
            {talking && nurse && lines.length > 0 && (
              <p role="alert" className="px-gutter-md py-2 rounded-full bg-success text-white font-label text-label-lg">
                Your nurse is on the line now. Please speak.
              </p>
            )}
            {lines.length > 0 && (
              <div ref={captions} aria-live="polite" className="w-full max-h-64 overflow-y-auto flex flex-col gap-2 text-left">
                {lines.map((l) => (
                  <p key={l.id} className={`max-w-[88%] px-3.5 py-2 rounded-[18px] text-body-md ${l.mine ? "self-end bg-primary text-on-primary" : "self-start bg-surface-card text-on-surface"}`}>
                    <span className="block font-label text-label-sm opacity-80">{l.mine ? "You" : "CareLine"}</span>
                    {l.text}
                  </p>
                ))}
              </div>
            )}
          </div>
          <div className="p-gutter-md rounded-[24px] bg-surface-card cl-soft-shadow border border-outline-variant/60 text-left w-full flex gap-3">
            <i className="bi bi-shield-check text-primary text-xl" aria-hidden="true" />
            <div className="flex flex-col gap-1">
              <div className="font-label text-label-md text-primary">{nurse && talking ? "You are talking to a nurse" : k.label}</div>
              <p className="text-body-sm text-text-secondary">
                {state === "error" && sheCalls
                  ? told === null ? "Telling your clinic…"
                    : told ? `${hospital} has been told to ring you. If you are in danger, do not wait for it: ask somebody near you to bring you to the hospital.`
                    : "Your clinic could not be told, because this phone has no connection. If you are in danger, ask somebody near you to bring you to the hospital."
                  : nurse ? `This is a nurse from ${hospital}, not the AI assistant. This call is not recorded.`
                  : state === "ringing" ? `${hospital} is being called for you. If you are in danger, keep this page open.`
                  : `You are speaking with CareLine's AI assistant for ${hospital}. ${k.about}`}
              </p>
              {talking && kind !== "family" && !nurse && <ShareWhere askNow={kind === "help"} />}
            </div>
          </div>
        </Reveal>

        <Reveal delay={0.16} className="w-full flex flex-col items-center gap-6 pb-4 lg:row-start-2 lg:col-start-2 lg:justify-center lg:self-stretch lg:gap-gutter-xl lg:bg-surface-card lg:cl-soft-shadow lg:rounded-[32px] lg:p-gutter-xl lg:border lg:border-outline-variant/60">
          {over && onEnd ? (
            <button type="button" onClick={onEnd} className="min-h-14 px-gutter-xl rounded-full bg-primary text-on-primary font-label text-label-lg">
              Close
            </button>
          ) : over ? (
            <div className="flex flex-col items-center gap-3">
            {state === "error" && sheCalls && (
              <button type="button" onClick={() => location.reload()} className="min-h-14 px-gutter-xl rounded-full bg-critical text-on-critical font-label text-label-lg inline-flex items-center gap-2">
                <i className="bi bi-telephone-fill" aria-hidden="true" /> Try again
              </button>
            )}
            <Link href="/mother" className="min-h-14 px-gutter-xl rounded-full bg-primary text-on-primary font-label text-label-lg inline-flex items-center gap-2">
              <i className="bi bi-house-heart-fill" aria-hidden="true" /> Back to home
            </Link>
            </div>
          ) : (
            <div className="flex items-start justify-center gap-gutter-xl">
              {control(muted ? "Unmute" : "Mute", muted ? "mic-mute-fill" : "mic-fill", muted, () => void toggleMute())}
              <div className="flex flex-col items-center gap-1.5 p-2">
                {onEnd ? (
                  <button type="button" onClick={() => hangUp()} aria-label="End call" className={END}>
                    <i className="bi bi-telephone-x-fill" aria-hidden="true" />
                  </button>
                ) : (
                  <Link href="/mother" onClick={() => hangUp()} aria-label="End call" className={END}>
                    <i className="bi bi-telephone-x-fill" aria-hidden="true" />
                  </Link>
                )}
                <span className="font-label text-label-sm text-on-surface">End call</span>
              </div>
            </div>
          )}
        </Reveal>
      </main>
    </div>
  );
}
