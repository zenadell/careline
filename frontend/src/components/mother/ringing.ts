/** What a phone must do when it rings, also when this page is not the one in front. */

import { makeTone, RATE, TONES, type ToneId } from "./tones";

/** Like setInterval, but on time in a tab that is in the background: there the browser lets a page's own timer run once a minute. */
export function onTime(ms: number, tick: () => void): () => void {
  let worker: Worker | null = null;
  let timer: ReturnType<typeof setInterval> | undefined;
  try {
    const url = URL.createObjectURL(new Blob([`setInterval(() => postMessage(0), ${ms})`], { type: "text/javascript" }));
    worker = new Worker(url);
    URL.revokeObjectURL(url);
    worker.onmessage = tick;
  } catch {
    timer = setInterval(tick, ms);
  }
  return () => {
    worker?.terminate();
    clearInterval(timer);
  };
}

let sound: AudioContext | null = null;

const CHOSEN = "careline-ringtone";
const made = new Map<ToneId, AudioBuffer>();

/** The ringtone that was chosen on this phone. */
export function ringtone(): ToneId {
  let id: string | null = null;
  try {
    id = localStorage.getItem(CHOSEN);
  } catch {} // a browser that keeps nothing
  return TONES.find((t) => t.id === id)?.id ?? TONES[0].id;
}

export function chooseRingtone(id: ToneId) {
  try {
    localStorage.setItem(CHOSEN, id);
  } catch {}
  dispatchEvent(new Event(CHOSEN));
}

export function onRingtone(changed: () => void): () => void {
  addEventListener(CHOSEN, changed);
  return () => removeEventListener(CHOSEN, changed);
}

function music(id: ToneId): AudioBuffer {
  const ready = made.get(id);
  if (ready) return ready;
  const samples = makeTone(id);
  const tone = new AudioBuffer({ length: samples.length, sampleRate: RATE });
  tone.copyToChannel(samples, 0);
  made.set(id, tone);
  return tone;
}

/** Plays the tone again and again. It begins softly and is at its full loudness after four seconds: nobody is startled out of sleep. */
function playTone(id: ToneId, from: number, to = 1): () => void {
  sound ??= new AudioContext();
  const ctx = sound;
  const loud = ctx.createGain();
  loud.gain.setValueAtTime(from, ctx.currentTime);
  loud.gain.linearRampToValueAtTime(to, ctx.currentTime + 4);
  loud.connect(ctx.destination);
  const tone = ctx.createBufferSource();
  tone.buffer = music(id);
  tone.loop = true;
  tone.connect(loud);
  tone.start(); // while the browser allows no sound yet, its clock stands still, and this begins with the first touch
  return () => {
    tone.stop();
    loud.disconnect();
  };
}

/** They have picked up, and the assistant is still waking up: quiet music, so that the line is never dead. */
export function holdMusic(): () => void {
  const stop = playTone("kalimba", 0.05, 0.12);
  void sound?.resume().catch(() => {});
  return stop;
}

/** To hear a ringtone before choosing it. */
export function tryRingtone(id: ToneId): () => void {
  const stop = playTone(id, 0.8);
  void sound?.resume().catch(() => {});
  return stop;
}

/** Browsers allow no sound before the first touch or key press on the page, so that one is used to get ready. */
export function readyToRing(): () => void {
  // The notification of a call asks this (public/sw.js): while the page is silent, the notification is what rings.
  const heard = (e: MessageEvent) => e.ports[0]?.postMessage(sound?.state === "running");
  navigator.serviceWorker?.addEventListener("message", heard);
  const wake = () => {
    sound ??= new AudioContext();
    if (sound.state !== "running") void sound.resume().catch(() => {});
  };
  const early = setTimeout(() => music(ringtone()), 1500); // so that the first ring does not wait for it
  if (navigator.userActivation?.hasBeenActive) wake();
  addEventListener("pointerdown", wake);
  addEventListener("keydown", wake);
  return () => {
    clearTimeout(early);
    navigator.serviceWorker?.removeEventListener("message", heard);
    removeEventListener("pointerdown", wake);
    removeEventListener("keydown", wake);
  };
}

/** What the one who calls hears until somebody picks up: a soft tone, one second on and three off. */
export function ringback(): () => void {
  sound ??= new AudioContext();
  const ctx = sound;
  const out = ctx.createGain();
  out.gain.value = 0.05;
  out.connect(ctx.destination);
  const once = () => {
    if (ctx.state !== "running") return;
    const tone = ctx.createOscillator();
    tone.frequency.value = 425;
    tone.connect(out);
    tone.start();
    tone.stop(ctx.currentTime + 1);
  };
  void ctx.resume().catch(() => {});
  once();
  const stop = onTime(4000, once);
  return () => {
    stop();
    out.disconnect();
  };
}

/** Plays the ringtone of this phone, shakes it and shows it on the tab, until it is stopped. `canBeHeard` tells if the browser lets it. */
export function ring(canBeHeard: (yes: boolean) => void, onTheTab = "CareLine is calling"): () => void {
  sound ??= new AudioContext();
  const ctx = sound;
  const stopTone = playTone(ringtone(), 0.4);
  const once = () => {
    canBeHeard(ctx.state === "running");
    navigator.vibrate?.([400, 200, 400]);
  };
  const title = document.title;
  let shown = false;
  const stopTitle = onTime(1000, () => {
    shown = !shown;
    document.title = shown ? `📞 ${onTheTab}` : title;
  });
  const again = () => ctx.state === "running" && once();
  ctx.addEventListener("statechange", again); // they touched the page: now it can be heard
  void ctx.resume().catch(() => {});
  once();
  const stopRing = onTime(3000, once);
  return () => {
    stopRing();
    stopTitle();
    ctx.removeEventListener("statechange", again);
    navigator.vibrate?.(0);
    stopTone();
    document.title = title;
  };
}
