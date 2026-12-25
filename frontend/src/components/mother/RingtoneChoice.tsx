"use client";

import { useEffect, useRef, useState, useSyncExternalStore } from "react";
import { chooseRingtone, onRingtone, ringtone, tryRingtone } from "./ringing";
import { TONES, type ToneId } from "./tones";

/** How long a tone plays when it is tried. */
const TRY = 6000;

/** The ringtone of this phone. One touch plays it and chooses it, the next one stops it. */
export function RingtoneChoice() {
  const chosen = useSyncExternalStore(onRingtone, ringtone, () => TONES[0].id);
  const [playing, setPlaying] = useState<ToneId | null>(null);
  const stop = useRef<() => void>(() => {});
  useEffect(() => () => stop.current(), []);

  const touch = (id: ToneId) => {
    stop.current();
    stop.current = () => {};
    if (playing === id) return setPlaying(null);
    chooseRingtone(id);
    const quiet = tryRingtone(id);
    const end = setTimeout(() => {
      stop.current();
      stop.current = () => {};
      setPlaying(null);
    }, TRY);
    stop.current = () => {
      clearTimeout(end);
      quiet();
    };
    setPlaying(id);
  };

  return (
    <section className="w-full bg-surface-card rounded-[28px] p-gutter-md lg:p-gutter-lg cl-soft-shadow border border-outline-variant/60 flex flex-col gap-3 text-left">
      <div>
        <h2 className="font-headline text-headline-sm text-dark-wine">Ringtone</h2>
        <p className="text-body-sm text-text-secondary">How CareLine rings on this phone. Touch one to hear it.</p>
      </div>
      <div className="flex flex-col gap-2">
        {TONES.map((t) => (
          <button
            key={t.id}
            type="button"
            aria-pressed={chosen === t.id}
            onClick={() => touch(t.id)}
            className={`flex items-center gap-3 min-h-14 px-gutter-md py-2 rounded-[20px] border text-left transition-colors ${
              chosen === t.id ? "border-primary bg-primary/10" : "border-outline-variant/60 hover:bg-primary/5"
            }`}
          >
            <i className={`bi ${playing === t.id ? "bi-stop-circle-fill" : "bi-play-circle-fill"} text-primary text-2xl`} aria-hidden="true" />
            <span className="flex-1">
              <span className="block font-label text-label-lg text-on-surface">{t.name}</span>
              <span className="block text-body-sm text-text-secondary">{t.about}</span>
            </span>
            {chosen === t.id && <i className="bi bi-check-lg text-primary text-xl" aria-hidden="true" />}
          </button>
        ))}
      </div>
    </section>
  );
}
