/** What a phone must do when it rings, also when this page is not the one in front. */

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

/** Browsers allow no sound before the first touch or key press on the page, so that one is used to get ready. */
export function readyToRing(): () => void {
  const wake = () => {
    sound ??= new AudioContext();
    if (sound.state !== "running") void sound.resume().catch(() => {});
  };
  if (navigator.userActivation?.hasBeenActive) wake();
  addEventListener("pointerdown", wake);
  addEventListener("keydown", wake);
  return () => {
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

/** Rings (two rings and a pause), shakes the phone and shows it on the tab, until it is stopped. `canBeHeard` tells if the browser lets it. */
export function ring(canBeHeard: (yes: boolean) => void, onTheTab = "CareLine is calling"): () => void {
  sound ??= new AudioContext();
  const ctx = sound;
  const out = ctx.createGain();
  out.connect(ctx.destination);
  const once = () => {
    canBeHeard(ctx.state === "running");
    navigator.vibrate?.([400, 200, 400]);
    if (ctx.state !== "running") return;
    for (const start of [0.05, 0.65]) {
      const at = ctx.currentTime + start;
      const loud = ctx.createGain();
      loud.connect(out);
      loud.gain.setValueAtTime(0, at);
      loud.gain.linearRampToValueAtTime(0.16, at + 0.03);
      loud.gain.setValueAtTime(0.16, at + 0.37);
      loud.gain.linearRampToValueAtTime(0, at + 0.42);
      for (const hertz of [400, 450]) {
        const tone = ctx.createOscillator();
        tone.frequency.value = hertz;
        tone.connect(loud);
        tone.start(at);
        tone.stop(at + 0.45);
      }
    }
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
    out.disconnect();
    document.title = title;
  };
}
