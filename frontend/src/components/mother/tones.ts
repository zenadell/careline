/** The ringtones of CareLine. They are played by this code, note by note, so there is nothing to download: they ring at once on the slowest
 *  network. Every tone is one piece of music that runs into itself without a gap. */

export const TONES = [
  { id: "kalimba", name: "Kalimba", about: "Thumb piano, warm and playful" },
  { id: "highlife", name: "Highlife", about: "Bright guitar, like a good morning in Enugu" },
  { id: "afrobeat", name: "Afrobeat", about: "Marimba and log drum, makes you move" },
] as const;
export type ToneId = (typeof TONES)[number]["id"];

type Voice = (seconds: number, hertz: number) => number;
type Note = [beat: number, midi: number, loud?: number];

const TAU = Math.PI * 2;
const hertz = (midi: number) => 440 * 2 ** ((midi - 69) / 12);
const sine = (f: number, t: number) => Math.sin(TAU * f * t);

/** A metal tine: a soft body, and two high partials that are gone at once. */
const tine: Voice = (t, f) =>
  sine(f, t) * Math.exp(-t * 3.2) + 0.32 * sine(2 * f, t) * Math.exp(-t * 5) + 0.2 * sine(5.4 * f, t) * Math.exp(-t * 26) + 0.1 * sine(8.9 * f, t) * Math.exp(-t * 48);
/** A wooden bar. */
const bar: Voice = (t, f) =>
  sine(f, t) * Math.exp(-t * 5.5) + 0.36 * sine(3.93 * f, t) * Math.exp(-t * 15) + 0.14 * sine(9.2 * f, t) * Math.exp(-t * 45);
/** A clean guitar string: every partial dies away faster than the one below it. */
const string: Voice = (t, f) => {
  let out = 0;
  for (let n = 1; n <= 8 && n * f < 9000; n++) out += (Math.sin((n * Math.PI) / 5) / n) * sine(n * f * (1 + 0.0002 * n * n), t) * Math.exp(-t * (2.4 + 1.5 * n));
  return 1.5 * out;
};
/** A log drum: it falls into its note. Overdriven, because a small speaker cannot play the deep part of it. */
const logDrum: Voice = (t, f) => {
  const turns = f * t + (f * 0.6 * (1 - Math.exp(-t * 28))) / 28;
  return Math.tanh(3.2 * Math.sin(TAU * turns) * Math.exp(-t * 5)) * 0.75;
};

/** The same "noise" every time. */
function noise(seed: number) {
  let s = seed;
  return () => {
    s = (s * 1103515245 + 12345) & 0x7fffffff;
    return s / 0x3fffffff - 1;
  };
}

class Tape {
  readonly samples: Float32Array<ArrayBuffer>;
  readonly rate: number;
  readonly bpm: number;
  constructor(rate: number, bpm: number, beats: number) {
    this.rate = rate;
    this.bpm = bpm;
    this.samples = new Float32Array(Math.round((beats * 60 * rate) / bpm));
  }
  private sound(seconds: number, at: (t: number) => number) {
    return Float32Array.from({ length: Math.round(seconds * this.rate) }, (_, i) => {
      const t = i / this.rate;
      return at(t) * Math.min(1, t / 0.002, (seconds - t) / 0.03); // no click at either end
    });
  }
  /** What is still sounding at the end goes on at the beginning: that is why the loop has no gap. */
  private add(beat: number, loud: number, sound: Float32Array) {
    const from = Math.round((beat * 60 * this.rate) / this.bpm);
    for (let i = 0; i < sound.length; i++) this.samples[(from + i) % this.samples.length] += loud * sound[i];
  }
  play(voice: Voice, notes: Note[], loud: number, seconds: number) {
    const keys = new Map<number, Float32Array>(); // every key is worked out once: a slow phone must not think while it should ring
    for (const [beat, midi, soft = 1] of notes) {
      const key = keys.get(midi) ?? this.sound(seconds, (t) => voice(t, hertz(midi)));
      keys.set(midi, key);
      this.add(beat, loud * soft, key);
    }
    return this;
  }
  shaker(beats: number[], loud: number) {
    const hiss = noise(7);
    let last = 0;
    const shake = this.sound(0.09, (t) => {
      const now = hiss();
      const high = now - last; // only the high part of it
      last = now;
      return high * Math.exp(-t * 55);
    });
    for (const [n, beat] of beats.entries()) this.add(beat, loud * (n % 2 ? 0.55 : 1), shake);
    return this;
  }
  /** A little room around it, and the same loudness for every tone. */
  done(room: number) {
    const dry = this.samples.slice();
    for (const [delay, much] of [[0.031, 0.5], [0.047, 0.4], [0.079, 0.3], [0.127, 0.2]]) {
      const back = Math.round(delay * this.rate);
      for (let i = 0; i < dry.length; i++) this.samples[i] += room * much * dry[(i - back + dry.length) % dry.length];
    }
    let power = 0;
    for (const s of this.samples) power += s * s;
    const gain = 0.2 / Math.sqrt(power / this.samples.length);
    for (let i = 0; i < this.samples.length; i++) this.samples[i] = 0.92 * Math.tanh(this.samples[i] * gain);
    return this.samples;
  }
}

const eighths = (beats: number) => Array.from({ length: beats * 2 }, (_, i) => i / 2);

/** Enough for everything in these tones, and half the work of a CD. */
export const RATE = 24000;

/** One round of the tone, to be looped. */
export function makeTone(id: ToneId, rate = RATE): Float32Array<ArrayBuffer> {
  if (id === "highlife") {
    // C - F - G - C, the guitar runs up and down the chord as in a highlife song
    return new Tape(rate, 116, 16)
      .play(string, [
        [0, 76], [0.5, 79], [1, 84], [1.5, 79], [2, 81, 0.8], [2.5, 79], [3, 76, 0.8], [3.5, 79],
        [4, 77], [4.5, 81], [5, 84], [5.5, 81], [6, 86, 0.8], [6.5, 84], [7, 81, 0.8], [7.5, 77],
        [8, 74], [8.5, 79], [9, 83], [9.5, 79], [10, 86, 0.8], [10.5, 83], [11, 79, 0.8], [11.5, 83],
        [12, 84], [12.5, 79], [13, 76, 0.8], [13.5, 79], [14, 84, 1.1],
      ], 0.5, 0.9)
      .play(string, [[0, 48], [1.5, 55], [2.5, 52], [4, 53], [5.5, 60], [6.5, 57], [8, 55], [9.5, 62], [10.5, 59], [12, 48], [13.5, 55], [14, 60]], 0.45, 0.8)
      .shaker(eighths(16), 0.07)
      .done(0.35);
  }
  if (id === "afrobeat") {
    // A minor, the marimba leaves out the first beat and the log drum answers it
    return new Tape(rate, 108, 16)
      .play(bar, [
        [0.5, 76], [1, 81], [1.75, 79], [2.5, 76], [3, 74, 0.8], [3.5, 76],
        [4.5, 76], [5, 81], [5.75, 84], [6.5, 81], [7, 79, 0.8], [7.5, 76],
        [8.5, 77], [9, 81], [9.75, 84], [10.5, 81], [11, 79, 0.8], [11.5, 77],
        [12.5, 79], [13, 83], [13.75, 86], [14.5, 83, 0.9], [15.25, 79, 0.8],
      ], 0.6, 0.7)
      .play(logDrum, [[0, 45], [1.5, 45, 0.7], [2.75, 52, 0.8], [4, 45], [5.5, 48, 0.7], [6.75, 52, 0.8], [8, 41], [9.5, 41, 0.7], [10.75, 48, 0.8], [12, 43], [13.5, 43, 0.7], [14.75, 50, 0.9]], 0.34, 0.5)
      .shaker(Array.from({ length: 64 }, (_, i) => i / 4).filter((_, i) => i % 4 !== 1), 0.06)
      .done(0.25);
  }
  // G major without its fourth and seventh: a call, its answer, the call again higher, and home
  return new Tape(rate, 104, 16)
    .play(tine, [
      [0, 79], [0.5, 83], [1, 86], [1.75, 88], [2.5, 86], [3, 83, 0.8],
      [4, 81], [4.5, 83], [5, 86], [5.75, 83], [6.5, 81], [7, 79, 0.8],
      [8, 83], [8.5, 86], [9, 91], [9.75, 88], [10.5, 86], [11, 83, 0.8],
      [12, 81], [12.5, 83], [13, 81, 0.8], [13.5, 79], [14, 79, 0.6], [14, 86, 0.6],
    ], 0.55, 1.5)
    .play(tine, [[0, 55], [1.5, 62], [2.5, 67, 0.7], [4, 52], [5.5, 59], [6.5, 64, 0.7], [8, 48], [9.5, 55], [10.5, 64, 0.7], [12, 50], [13.5, 57], [14.5, 62, 0.7]], 0.5, 1.4)
    .shaker(eighths(16).filter((b) => b % 1), 0.05)
    .done(0.45);
}
