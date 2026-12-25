"use client";

import { useCallback, useEffect, useState } from "react";
import { LogoMark } from "@/components/ui/Logo";
import { phoneLogout, ringingCall } from "@/lib/api/actions";
import type { BLastFamilyCall } from "@/lib/api/backend";
import { ActiveCall } from "./ActiveCall";
import { DeclineCall } from "./DeclineCall";
import { AnswerIcon, IncomingCall } from "./IncomingCall";
import { clearNotifications, tappedToAnswer } from "./closedRing";
import { RingtoneChoice } from "./RingtoneChoice";
import { RingWhenClosed } from "./RingWhenClosed";
import { onTime, readyToRing } from "./ringing";
import { openFresh } from "@/lib/openFresh";

/** The phone of her husband, sister or neighbour: quiet, until CareLine needs somebody to bring her to a hospital. */
export function FamilyPhone({ name, people }: { name: string; people: { name: string; relationship: string; clinic: string }[] }) {
  const [about, setAbout] = useState<string | null>(null); // who the ringing call is about
  const [last, setLast] = useState<BLastFamilyCall | null>(null); // the case that is still open
  const [talking, setTalking] = useState(false);
  const end = useCallback(() => {
    setTalking(false);
    setAbout(null);
  }, []);

  useEffect(readyToRing, []);
  useEffect(() => void clearNotifications().catch(() => {}), [about]);
  useEffect(() => {
    if (talking) return;
    let live = true;
    const check = () =>
      ringingCall("family").then(
        async (c) => {
          const tapped = await tappedToAnswer(); // asked also when it is over: the tap was for that call, and not for the next one
          if (!live) return;
          setAbout(c.ringing ? (c.about ?? "") : null);
          if (c.ringing && tapped) setTalking(true);
          if (!c.ringing) setLast(c.last ?? null);
        },
        () => {}, // offline: try again
      );
    void check();
    const stop = onTime(2000, check);
    return () => {
      live = false;
      stop();
    };
  }, [talking]);

  const clinic = (people.find((p) => p.name === about) ?? people[0])?.clinic ?? "her clinic";
  if (talking) return <ActiveCall hospital={clinic} kind="family" onEnd={end} />;
  if (about !== null) {
    return (
      <IncomingCall
        from="CareLine is calling you"
        title={about ? `${about} needs you` : "She needs you"}
        lines={[clinic]}
        about={`${about || "She"} has told CareLine about a danger sign and needs somebody to bring her to a hospital. Please answer.`}
        decline={<DeclineCall portal="family" onDone={end} />}
        answer={
          <button type="button" onClick={() => setTalking(true)} aria-label="Accept call" className="relative w-[72px] h-[72px]">
            <AnswerIcon />
          </button>
        }
      />
    );
  }
  return (
    <main className="min-h-screen bg-cream flex flex-col items-center justify-center gap-gutter-lg p-gutter-lg text-center">
      <span className="w-14 h-14 rounded-full bg-primary text-on-primary flex items-center justify-center">
        <LogoMark size={28} />
      </span>
      <div className="flex flex-col gap-2 max-w-md">
        <h1 className="font-headline text-headline-lg text-dark-wine">Hello {name.split(" ")[0]}</h1>
        <p className="text-body-lg text-on-surface">
          {last ? "Keep this page open." : "All is quiet. If something is wrong and she cannot get to a hospital by herself, this page rings."}
        </p>
      </div>
      {last && <SheNeedsYou last={last} />}
      <RingWhenClosed portal="family" />
      <ul className="w-full max-w-md flex flex-col gap-2">
        {people.map((p) => (
          <li key={p.name + p.clinic} className="flex items-center gap-3 p-gutter-md rounded-[24px] bg-surface-card cl-soft-shadow border border-outline-variant/60 text-left">
            <i className="bi bi-heart-fill text-primary text-xl" aria-hidden="true" />
            <span>
              <span className="block font-label text-label-lg text-on-surface">{p.name}</span>
              <span className="block text-body-sm text-text-secondary">
                You are her emergency contact{p.relationship && ` (${p.relationship})`} • {p.clinic}
              </span>
            </span>
          </li>
        ))}
      </ul>
      <div className="w-full max-w-md">
        <RingtoneChoice />
      </div>
      <button
        type="button"
        onClick={async () => {
          await phoneLogout("family").catch(() => {});
          await openFresh("/family/login");
        }}
        className="font-label text-label-md text-primary"
      >
        Sign out
      </button>
    </main>
  );
}

/** After the call, or when they missed it: what it was about, and where she must be taken. */
function SheNeedsYou({ last }: { last: BLastFamilyCall }) {
  const { go_to: to } = last;
  return (
    <section role="alert" className={`w-full max-w-md p-gutter-lg rounded-[24px] text-left flex flex-col gap-3 ${last.coming ? "bg-success-container text-on-success-container" : "bg-critical-container text-on-critical-container"}`}>
      <h2 className="font-headline text-headline-md">{last.coming ? `Thank you. ${last.about} knows that you are coming.` : last.picked_up ? `${last.about} still needs to get to a hospital` : `You missed a call about ${last.about}`}</h2>
      {!last.picked_up && (
        <p className="text-body-lg">
          She has a danger sign and cannot get to a hospital by herself. {last.rings_again ? "CareLine rings you again in two minutes." : "Her nurses are trying to reach her."} If you can, go to her now.
        </p>
      )}
      {last.told.length > 0 && <p className="text-body-md">She told CareLine about: {last.told.join(", ")}.</p>}
      <p className="text-body-md">
        Take her to <strong>{to.name}</strong>
        {to.address && `, ${to.address}`}.
      </p>
      {to.phone && (
        <a href={`tel:${to.phone.replace(/\s/g, "")}`} className="self-start inline-flex items-center gap-2 px-5 py-2.5 rounded-full bg-primary text-on-primary font-label text-label-lg">
          <i className="bi bi-telephone-fill" aria-hidden="true" /> Call {to.name}
        </a>
      )}
    </section>
  );
}
