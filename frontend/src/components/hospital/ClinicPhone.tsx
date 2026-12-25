"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import { onTime, readyToRing, ring } from "@/components/mother/ringing";
import { useCareLineCall } from "@/components/mother/useCareLineCall";
import { Icon } from "@/components/ui/Icon";
import { button, field } from "@/components/ui/button";
import { acknowledgeAlert, callsAtTheClinic, joinHerCall, letAiAnswer, nurseHangsUp, pickUp, ringPatient, saveCallNote } from "@/lib/api/actions";
import type { BRinging, BWanted, BWithAi } from "@/lib/api/backend";
import { ApiError, errorMessage } from "@/lib/api/errors";

const CALL_HER = "careline:call-her";
const RINGS_AGAIN = 45_000; // ms after "Not now", if still nobody has her
interface Patient {
  id: string | null; // null: a patient of another facility, whose nurses did not react
  name: string;
}
/** Rings a patient from any page of the dashboard. The phone below does the rest. */
export const callHerMyself = (patient: Patient & { id: string }) => dispatchEvent(new CustomEvent<Patient>(CALL_HER, { detail: patient }));

/** A browser gives the microphone only to a secure page (https, or localhost), and only if the nurse has not refused it. */
async function hasMicrophone(): Promise<boolean> {
  if (!window.isSecureContext) return false;
  try {
    return (await navigator.permissions.query({ name: "microphone" as PermissionName })).state !== "denied";
  } catch {
    return true; // this browser does not tell
  }
}

const CARD = "fixed bottom-4 right-4 left-4 sm:left-auto sm:w-96 z-50 cl-card !rounded-3xl p-5 flex flex-col gap-gutter-md shadow-2xl border-2 border-primary/40";

/**
 * The clinic's phone. It is on every page of the dashboard, so that a call goes on while the nurse opens the patient's file.
 * Patients who call ring here first, if the clinic has chosen so. If nobody picks up, the backend gives the call to the AI.
 * A woman in danger always rings here, also while the AI is with her: the nurse comes on that same call.
 */
export function ClinicPhone() {
  const [ringing, setRinging] = useState<(BRinging & { until: number })[]>([]);
  const [wanted, setWanted] = useState<BWanted[]>([]);
  const [withAi, setWithAi] = useState<BWithAi[]>([]);
  const [notNow, setNotNow] = useState<Record<string, number>>({}); // alert -> when it rings again
  // callId: her own call, that rang here. alertId: she is on the line with the AI, and the nurse joins them
  const [talk, setTalk] = useState<{ with: Patient; callId?: string; alertId?: string } | null>(null);
  const [signedOut, setSignedOut] = useState(false);
  const [canTalk, setCanTalk] = useState(true);
  const busy = talk !== null;

  useEffect(readyToRing, []);
  useEffect(() => {
    let live = true;
    const check = async () => {
      const microphone = await hasMicrophone();
      if (live) setCanTalk(microphone);
      await callsAtTheClinic(!busy && microphone).then(
        (r) => {
          if (!live) return;
          setSignedOut(false);
          setRinging(r.ringing.map((c) => ({ ...c, until: Date.now() + c.seconds_left * 1000 })));
          setWanted(r.wanted);
          setWithAi(r.with_ai ?? []); // missing while a new version goes online: this page can be newer than the backend
          setNotNow((all) => (Object.values(all).some((t) => t < Date.now()) ? Object.fromEntries(Object.entries(all).filter(([, t]) => t >= Date.now())) : all));
        },
        (e) => {
          if (!live) return;
          setRinging([]);
          setWanted([]);
          setWithAi([]);
          setSignedOut(e instanceof ApiError && e.status === 401);
        },
      );
    };
    void check();
    const stop = onTime(2500, check);
    return () => {
      live = false;
      stop();
    };
  }, [busy]);
  useEffect(() => {
    const start = (e: Event) => setTalk((now) => now ?? { with: (e as CustomEvent<Patient>).detail });
    addEventListener(CALL_HER, start);
    return () => removeEventListener(CALL_HER, start);
  }, []);
  const close = useCallback(() => setTalk(null), []);

  if (talk) return <Talk key={talk.callId ?? talk.alertId ?? talk.with.id} patient={talk.with} callId={talk.callId} alertId={talk.alertId} onClose={close} />;
  const call = ringing[0];
  if (call) {
    return (
      <Ringing
        key={call.call_id}
        call={call}
        more={ringing.length - 1}
        canTalk={canTalk}
        onPickUp={() => setTalk({ with: { id: call.patient_id, name: call.name }, callId: call.call_id })}
        onLetAi={() => {
          setRinging((all) => all.filter((c) => c.call_id !== call.call_id));
          letAiAnswer(call.call_id).catch(() => {}); // the AI takes it anyway in a few seconds
        }}
      />
    );
  }
  const needs = wanted.find((w) => !(w.alert_id in notNow));
  if (needs) {
    return (
      <Wanted
        key={needs.alert_id}
        she={needs}
        more={wanted.length - 1}
        canTalk={canTalk}
        onTalk={async () => {
          const her = { id: needs.patient_id, name: needs.name };
          if (needs.need === "join") return setTalk({ with: her, alertId: needs.alert_id });
          await acknowledgeAlert(needs.alert_id).catch(() => {}); // a colleague was a second faster: she can still be called
          setTalk({ with: her });
        }}
        onNotNow={() => setNotNow((all) => ({ ...all, [needs.alert_id]: Date.now() + RINGS_AGAIN }))}
      />
    );
  }
  if (signedOut) {
    return (
      <div role="status" className={`${CARD} !border-warning/50`}>
        <p className="text-body-md text-on-surface">You are signed out, because nobody used this page for a while. Patients’ calls do not ring here now: CareLine’s AI answers them.</p>
        <Link href="/login" className={button.primary}>Sign in again</Link>
      </div>
    );
  }
  const talking = withAi[0];
  if (talking) {
    return (
      <Link href={`/calls?call=${talking.call_id}`} role="status" className={`${CARD} !flex-row items-center !gap-3 !p-4 hover:!border-primary`}>
        <span className="w-10 h-10 shrink-0 rounded-full bg-primary text-on-primary flex items-center justify-center">
          <Icon name="call" size={20} />
        </span>
        <span className="min-w-0">
          <span className="block font-label text-label-lg text-on-surface">{talking.name} called</span>
          <span className="block text-body-sm text-text-secondary">
            CareLine’s AI is talking to her now.{withAi.length > 1 && ` ${withAi.length - 1} more on the line.`} <span className="text-primary underline">See the call</span>
          </span>
        </span>
      </Link>
    );
  }
  return null;
}

/** She is in danger and nobody has her yet. This rings until a nurse of any facility that was asked talks to her, or her family has said yes. */
function Wanted({ she, more, canTalk, onTalk, onNotNow }: { she: BWanted; more: number; canTalk: boolean; onTalk: () => void; onNotNow: () => void }) {
  const [heard, setHeard] = useState(true);
  const first = she.name.split(" ")[0];
  const onTheLine = she.need === "join";
  useEffect(() => (she.rings ? ring(setHeard, `${first} is in danger`) : undefined), [first, she.rings]);
  return (
    <section role="alertdialog" aria-label={`${she.name} is in danger and needs a nurse now`} className={`${CARD} !border-critical`}>
      <div className="flex items-center gap-gutter-md">
        <span className="relative w-14 h-14 shrink-0">
          {she.rings && <span aria-hidden="true" className="absolute inset-0 rounded-full bg-critical/40 cl-pulse-ring" />}
          <span className="relative w-14 h-14 rounded-full bg-critical text-on-critical flex items-center justify-center">
            <Icon name="emergency" size={28} />
          </span>
        </span>
        <div className="min-w-0">
          <p className="font-headline text-headline-md text-on-surface">{she.name} needs a nurse now</p>
          <p className="text-body-md text-text-secondary">
            {onTheLine ? "She is on the line with CareLine’s AI" : "Her call is over, and nobody has her yet"}
            {she.weeks !== null && ` • ${she.weeks} weeks pregnant`}
          </p>
        </div>
      </div>
      <div className="px-3 py-2 rounded-xl bg-critical-container text-on-critical-container flex flex-col gap-1">
        <p className="font-label text-label-md first-letter:uppercase">{she.signs.join(", ") || "Danger sign"}</p>
        <p className="text-body-md">She cannot be left alone. {she.family}</p>
        {she.from_facility && <p className="text-body-md">She is a patient of {she.from_facility}. Nobody there has reacted yet, or you are nearer to her.</p>}
      </div>
      <div className="flex flex-wrap gap-2">
        <button type="button" onClick={onTalk} disabled={!canTalk} className={`${button.primary} flex-1 min-h-12 !bg-critical !text-on-critical`}>
          <Icon name="call" size={20} /> {onTheLine ? "Talk to her now" : "Call her now"}
        </button>
        <button type="button" onClick={onNotNow} className={`${button.secondary} min-h-12`}>Not now</button>
      </div>
      {!canTalk && <p className="text-body-sm text-critical">This browser does not give this page the microphone. Allow it next to the address, or open this page in Chrome on the computer.</p>}
      <p role="status" className="text-body-sm text-text-secondary">
        {she.rings
          ? onTheLine ? "You come on the same call. The AI tells her who you are, and leaves." : "It stops here when you press the button."
          : "A nurse here has taken this case, and has not talked to her yet."}
        {more > 0 && ` ${more} more ${more === 1 ? "woman needs" : "women need"} a nurse.`}
        {she.rings && !heard && " Click anywhere to hear it ring."}{" "}
        <Link href={`/alerts/${she.alert_id}`} className="font-label text-primary underline">Open the alert</Link>
      </p>
    </section>
  );
}

function Ringing({ call, more, canTalk, onPickUp, onLetAi }: { call: BRinging & { until: number }; more: number; canTalk: boolean; onPickUp: () => void; onLetAi: () => void }) {
  const [heard, setHeard] = useState(true);
  const [left, setLeft] = useState(call.seconds_left);
  const first = call.name.split(" ")[0];
  useEffect(() => ring(setHeard, `${first} is calling`), [first]);
  useEffect(() => {
    const t = setInterval(() => setLeft(Math.max(0, Math.round((call.until - Date.now()) / 1000))), 500);
    return () => clearInterval(t);
  }, [call.until]);
  return (
    <section role="alertdialog" aria-label={`${call.name} is calling`} className={CARD}>
      <div className="flex items-center gap-gutter-md">
        <span className="relative w-14 h-14 shrink-0">
          <span aria-hidden="true" className="absolute inset-0 rounded-full bg-success/40 cl-pulse-ring" />
          <span className="relative w-14 h-14 rounded-full bg-success text-white flex items-center justify-center">
            <Icon name="call" size={26} />
          </span>
        </span>
        <div className="min-w-0">
          <p className="font-headline text-headline-md text-on-surface">{call.name}</p>
          <p className="text-body-md text-text-secondary">
            is calling the clinic{call.weeks !== null && ` • ${call.weeks} weeks pregnant`}
          </p>
        </div>
      </div>
      {call.danger && <p className="px-3 py-2 rounded-xl bg-critical-container text-on-critical-container font-label text-label-md">She has an open critical alert.</p>}
      <div className="flex flex-wrap gap-2">
        <button type="button" onClick={onPickUp} disabled={!canTalk} className={`${button.primary} flex-1 min-h-12 !bg-success !text-white`}>
          <Icon name="call" size={20} /> Pick up
        </button>
        <button type="button" onClick={onLetAi} className={`${button.secondary} min-h-12`}>
          Let the AI answer
        </button>
      </div>
      {!canTalk && <p className="text-body-sm text-critical">This browser does not give this page the microphone. Allow it next to the address, or open this page in Chrome on the computer.</p>}
      <p role="status" className="text-body-sm text-text-secondary">
        {left > 0 ? `If nobody picks up, CareLine’s AI answers in ${left} seconds.` : "CareLine’s AI is taking the call…"}
        {more > 0 && ` ${more} more ${more === 1 ? "patient is" : "patients are"} calling.`}
        {!heard && " Click anywhere to hear it ring."}
      </p>
    </section>
  );
}

function Talk({ patient, callId, alertId, onClose }: { patient: Patient; callId?: string; alertId?: string; onClose: () => void }) {
  const id = useRef<string>(undefined); // once it is hers
  const gone = useRef(false); // she hung up before it was ringing
  const join = useCallback(async () => {
    if (callId) {
      const pass = await pickUp(callId);
      id.current = callId;
      return pass;
    }
    const pass = await (alertId ? joinHerCall(alertId) : ringPatient(patient.id!));
    id.current = pass.call_id;
    if (gone.current) void nurseHangsUp(pass.call_id).catch(() => {});
    return pass;
  }, [callId, alertId, patient.id]);
  const { state, error, muted, handingOver, toggleMute, hangUp } = useCareLineCall(join);
  const first = patient.name.split(" ")[0];
  const over = state === "ended" || state === "error";
  const [seconds, setSeconds] = useState(0);
  const [talked, setTalked] = useState<boolean | null>(null);
  const [note, setNote] = useState("");
  const [problem, setProblem] = useState("");
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    gone.current = over;
    return () => {
      gone.current = true;
    };
  }, [over]);
  useEffect(() => {
    if (state !== "talking") return;
    const t = setInterval(() => setSeconds((s) => s + 1), 1000);
    return () => clearInterval(t);
  }, [state]);
  useEffect(() => {
    if (over) {
      if (id.current) nurseHangsUp(id.current).then((r) => setTalked(r.talked), () => setTalked(seconds > 0));
      return;
    }
    const stay = (e: BeforeUnloadEvent) => e.preventDefault(); // closing the page would hang up on her
    addEventListener("beforeunload", stay);
    return () => removeEventListener("beforeunload", stay);
  }, [over]); // eslint-disable-line react-hooks/exhaustive-deps

  const clock = `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;
  const says = {
    connecting: "Connecting…",
    ringing: `Ringing ${first}…`,
    talking: handingOver ? `CareLine is telling ${first} that you are here. You can hear both…` : `You are talking • ${clock}`,
    ended: talked === false ? `${first} did not pick up` : seconds ? `Call ended • ${clock}` : "Call ended",
    error: "Not connected",
  }[state];

  return (
    <section role="dialog" aria-label={`Call with ${patient.name}`} className={CARD}>
      <div className="flex items-center gap-gutter-md">
        <span className="relative w-14 h-14 shrink-0">
          {!over && <span aria-hidden="true" className="absolute inset-0 rounded-full bg-primary/40 cl-pulse-ring" />}
          <span className={`relative w-14 h-14 rounded-full flex items-center justify-center ${over ? "bg-surface-subtle text-text-secondary" : "bg-primary text-on-primary"}`}>
            <Icon name={over ? "call_end" : "call"} size={26} />
          </span>
        </span>
        <div className="min-w-0 flex-1">
          <p className="font-headline text-headline-md text-on-surface">{patient.name}</p>
          <p role="status" className="text-body-md text-text-secondary tabular-nums">{says}</p>
        </div>
        {(patient.id || alertId) && (
          <Link href={patient.id ? `/patients/${patient.id}` : `/alerts/${alertId}`} className={button.small}>
            {patient.id ? "Her file" : "The alert"}
          </Link>
        )}
      </div>

      {state === "error" && <p role="alert" className="text-body-md text-critical">{error}</p>}
      {!over && (
        <div className="flex gap-2">
          <button type="button" aria-pressed={muted} onClick={() => void toggleMute()} disabled={state !== "talking" || handingOver} className={`${button.secondary} flex-1 min-h-12`}>
            <Icon name={muted ? "mic_off" : "mic"} size={20} /> {muted ? "Unmute" : "Mute"}
          </button>
          <button type="button" onClick={hangUp} className={`${button.primary} flex-1 min-h-12 !bg-critical !text-on-critical`}>
            <Icon name="call_end" size={20} /> Hang up
          </button>
        </div>
      )}
      {!over && <p className="text-body-sm text-text-secondary">This call is not recorded. You can open other pages while you talk.</p>}

      {over && talked && (
        <form
          className="flex flex-col gap-2"
          onSubmit={async (e) => {
            e.preventDefault();
            setSaving(true);
            try {
              await saveCallNote(id.current!, note.trim());
              onClose();
            } catch (err) {
              setProblem(errorMessage(err));
              setSaving(false);
            }
          }}
        >
          <label htmlFor="call-note" className="font-label text-label-md text-on-surface">What did she say, and what happens next?</label>
          <textarea id="call-note" rows={3} maxLength={2000} value={note} onChange={(e) => setNote(e.target.value)} className={field} />
          {problem && <p role="alert" className="text-body-sm text-critical">{problem}</p>}
          <div className="flex gap-2">
            <button type="submit" disabled={saving || !note.trim()} className={`${button.primary} flex-1`}>{saving ? "Saving…" : "Save note"}</button>
            <button type="button" onClick={onClose} className={button.secondary}>No note</button>
          </div>
        </form>
      )}
      {over && !talked && (
        <button type="button" onClick={onClose} className={button.secondary}>Close</button>
      )}
    </section>
  );
}
