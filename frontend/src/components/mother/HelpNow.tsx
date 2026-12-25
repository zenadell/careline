"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { helpStatus } from "@/lib/api/actions";
import type { BHelp } from "@/lib/api/backend";

const tel = (n: string) => `tel:${n.replace(/\s/g, "")}`;

/** "I need help now", and after a danger sign what CareLine is doing for her, live. */
export function HelpNow() {
  const [help, setHelp] = useState<BHelp>({ active: false });
  useEffect(() => {
    let live = true;
    const check = () => helpStatus().then((h) => live && setHelp(h), () => {}); // offline: what she sees stays
    void check();
    const t = setInterval(check, 4000);
    return () => {
      live = false;
      clearInterval(t);
    };
  }, []);

  const button = (
    <Link href="/mother/call/help" prefetch={false} className="w-full min-h-16 px-gutter-md rounded-full bg-critical text-on-critical flex items-center justify-center gap-3 font-label text-label-lg cl-soft-shadow transition-transform duration-surface-enter hover:-translate-y-0.5">
      <i className="bi bi-telephone-outbound-fill text-xl" aria-hidden="true" /> I need help now
    </Link>
  );
  if (!help.active) {
    return (
      <div className="flex flex-col gap-2">
        {button}
        <p className="text-body-sm text-text-secondary text-center">Your nurse or CareLine answers, day or night, and helps you to get to a hospital.</p>
      </div>
    );
  }

  const who = help.family_name ?? "your family";
  const family = {
    "": "",
    waiting: `CareLine calls ${who} if you cannot go`,
    calling: `CareLine is calling ${who} right now`,
    talking: `CareLine is talking to ${who} right now`,
    silent: `${who} cannot hear CareLine ring. If you can, call ${who} yourself`,
    coming: `${who} is coming to bring you`,
    cannot: `${who} cannot come`,
    not_reached: `${who} did not answer yet`,
    hospital: "",
  }[help.family];
  const steps: { text: string; icon: string; done: boolean }[] = [
    { text: help.nurse_seen ? "A nurse has your case" : `Your nurses are being called${help.also_asked.length ? `, and those of ${help.also_asked.join(" and ")}` : ""}`, icon: "bell-fill", done: help.nurse_seen },
    ...(help.can_go ? [{ text: "You are on your way to the hospital", icon: "geo-fill", done: true }] : family ? [{ text: family, icon: "people-fill", done: help.family === "coming" }] : []),
    ...(help.staff_called ? [{ text: "The nurses were told that nobody is bringing you, and to take charge", icon: "hospital-fill", done: help.nurse_seen }] : []),
  ];
  return (
    <section aria-live="polite" className="rounded-[28px] bg-critical-container border-2 border-critical/40 p-gutter-md lg:p-gutter-lg flex flex-col gap-gutter-md">
      <div>
        <h2 className="font-headline text-headline-md text-on-critical-container">You are not alone. CareLine is getting you help.</h2>
        <p className="text-body-lg text-on-critical-container">
          {help.can_go || help.family === "coming" ? "You are going to " : "Do not go alone. If you are not on a call, press the red button and stay on the line. You will be brought to "}
          <strong>{help.hospital.name}</strong>
          {help.hospital.address && `, ${help.hospital.address}`}.
        </p>
      </div>
      <ul className="flex flex-col gap-2">
        {steps.map((s) => (
          <li key={s.text} className="flex items-center gap-3 p-3 rounded-[20px] bg-surface-card text-body-md text-on-surface">
            <i className={`bi bi-${s.done ? "check-circle-fill text-success" : `${s.icon} text-critical`} text-xl`} aria-hidden="true" /> {s.text}
          </li>
        ))}
      </ul>
      <div className="flex flex-col sm:flex-row gap-gutter-sm">
        {button}
        {help.hospital.phone && (
          <a href={tel(help.hospital.phone)} className="w-full min-h-16 px-gutter-md rounded-full bg-surface-card text-primary flex items-center justify-center gap-2 font-label text-label-lg border border-outline-variant/60">
            <i className="bi bi-hospital" aria-hidden="true" /> Call the hospital
          </a>
        )}
      </div>
    </section>
  );
}
