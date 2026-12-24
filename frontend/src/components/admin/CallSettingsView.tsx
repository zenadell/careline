"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { CardHeader } from "@/components/dashboard/widgets";
import { Icon } from "@/components/ui/Icon";
import { Switch } from "@/components/ui/Switch";
import { button, field } from "@/components/ui/button";
import { useToast } from "@/components/ui/useToast";
import { saveCallSettings, wakeVoiceAgent } from "@/lib/api/actions";
import type { AdminCallSettings } from "@/lib/api/admin";
import { errorMessage } from "@/lib/api/errors";

type Settings = Omit<AdminCallSettings, "updated_at">;

const minutes = (n: number) => (n % 60 ? `${n} minutes` : n === 60 ? "1 hour" : `${n / 60} hours`);
/** The usual choices, and the current one if somebody set another through the API. */
const choices = (usual: number[], now: number) => [...new Set([...usual, now])].sort((a, b) => a - b);

const PLACES: { id: Settings["agent_place"]; label: string; about: string }[] = [
  { id: "server", label: "LiveKit's server", about: "Strong, steady internet on her side, also when yours is weak. She is woken up while the phone still rings." },
  { id: "computer", label: "This computer", about: "The spare, for when LiveKit's server cannot be reached. She then runs beside the CareLine backend." },
];

/** How CareLine calls, for every facility. Each change is saved at once and used from the next call on. */
export function CallSettingsView({ settings }: { settings: Settings }) {
  const router = useRouter();
  const { toast, node } = useToast();
  const [s, setS] = useState(settings);
  const [busy, setBusy] = useState(false);
  const [waking, setWaking] = useState(false);
  const [woken, setWoken] = useState<{ ok: boolean; text: string } | null>(null); // stays: before a demo, a fading message is missed

  const save = async (change: Partial<Settings>, done = "Saved. The next call uses it.") => {
    const before = s;
    setS({ ...s, ...change });
    setBusy(true);
    try {
      await saveCallSettings(change);
      toast(done);
      router.refresh();
    } catch (e) {
      setS(before);
      toast(errorMessage(e), "error");
    } finally {
      setBusy(false);
    }
  };

  const wake = async () => {
    setWaking(true);
    setWoken(null);
    try {
      const { seconds } = await wakeVoiceAgent();
      setWoken({ ok: true, text: `She is awake and ready for a call. It took ${Math.max(1, Math.round(seconds))} seconds.` });
    } catch (e) {
      setWoken({ ok: false, text: errorMessage(e) });
    } finally {
      setWaking(false);
    }
  };

  const pick = (label: string, key: "ring_minutes" | "tries" | "retry_minutes", usual: number[], text: (n: number) => string) => (
    <label className="flex flex-col gap-1">
      <span className="font-label text-label-md text-on-surface">{label}</span>
      <select value={s[key]} disabled={busy} onChange={(e) => save({ [key]: Number(e.target.value) })} className={field}>
        {choices(usual, s[key]).map((n) => (
          <option key={n} value={n}>
            {text(n)}
          </option>
        ))}
      </select>
    </label>
  );

  return (
    <section className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
      <article className="lg:col-span-7 cl-card p-5 flex flex-col gap-4 cl-fade-up">
        <CardHeader title="Every call" subtitle="For all facilities" />
        <Switch
          label="Call mothers automatically"
          hint={s.automatic_calls ? "Each mother is called on her check-in days, at her facility's call time." : "Paused. Only “Let the AI call” and family alerts after a danger sign still ring."}
          checked={s.automatic_calls}
          disabled={busy}
          onChange={(e) => save({ automatic_calls: e.target.checked }, e.target.checked ? "Automatic calls are on" : "Automatic calls are paused")}
        />
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
          {pick("Let it ring for", "ring_minutes", [1, 2, 5, 10, 15, 30], (n) => (n === 1 ? "1 minute" : `${n} minutes`))}
          {pick("Call at most", "tries", [1, 2, 3, 4, 5], (n) => (n === 1 ? "once" : `${n} times`))}
          {pick("Try again after", "retry_minutes", [30, 60, 120, 240], minutes)}
        </div>
        <p className="text-body-sm text-text-secondary -mt-1">Mothers are only called again between 8:00 and 20:00. A family that must hear about a danger sign is tried again after 5 minutes.</p>
        <h3 className="font-label text-label-lg text-on-surface mt-1">How she sounds</h3>
        <Switch
          label="A quiet clinic behind her"
          hint="People talking softly, far away. Her keyboard is always heard when she writes something down."
          checked={s.clinic_sounds}
          disabled={busy}
          onChange={(e) => save({ clinic_sounds: e.target.checked })}
        />
        <Switch label="Small human sounds" hint="A breath, a sniff or a cough now and then." checked={s.small_sounds} disabled={busy} onChange={(e) => save({ small_sounds: e.target.checked })} />
        <Switch
          label="Jokes and laughter"
          hint="Off: she stays warm, but calm. She never jokes about pain or a danger sign."
          checked={s.jokes}
          disabled={busy}
          onChange={(e) => save({ jokes: e.target.checked })}
        />
      </article>

      <article className="lg:col-span-5 cl-card p-5 flex flex-col gap-4 cl-fade-up">
        <CardHeader title="Where she runs" subtitle="The computer that CareLine's voice works on" />
        <fieldset className="flex flex-col gap-2">
          <legend className="sr-only">Where she runs</legend>
          {PLACES.map((p) => (
            <label
              key={p.id}
              className="cursor-pointer flex items-center gap-3 rounded-2xl border border-outline-variant bg-canvas-raised px-3.5 py-2.5 transition-colors has-[:checked]:border-primary has-[:checked]:bg-soft-blush/60"
            >
              <input
                type="radio"
                name="agent_place"
                value={p.id}
                checked={s.agent_place === p.id}
                disabled={busy}
                onChange={() => save({ agent_place: p.id }, `She now runs on ${p.id === "server" ? "LiveKit's server" : "this computer"}`)}
                className="w-4 h-4 shrink-0 border-outline bg-surface-card text-primary checked:bg-primary focus:ring-primary"
              />
              <span>
                <span className="block font-label text-label-md text-on-surface">{p.label}</span>
                <span className="block text-body-sm text-text-secondary">{p.about}</span>
              </span>
            </label>
          ))}
        </fieldset>
        {s.agent_place === "server" && (
          <div className="flex flex-wrap items-center justify-between gap-3">
            <p role="status" className={`text-body-sm flex-1 min-w-[12rem] ${woken ? "flex items-start gap-1.5 text-on-surface" : "text-text-secondary"}`}>
              {woken ? (
                <>
                  <Icon name={woken.ok ? "check_circle" : "error"} size={18} className={woken.ok ? "text-success" : "text-critical"} />
                  <span>{woken.text}</span>
                </>
              ) : (
                "She sleeps when nobody calls. Wake her up just before a demo, and the first call starts faster."
              )}
            </p>
            <button type="button" onClick={wake} disabled={waking} className={button.secondary}>
              <Icon name={waking ? "progress_activity" : "wb_sunny"} size={18} className={waking ? "animate-spin" : ""} />
              {waking ? "Waking her up…" : "Wake her up"}
            </button>
          </div>
        )}
      </article>
      {node}
    </section>
  );
}
