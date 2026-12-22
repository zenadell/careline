import { SleepingBaby } from "./SleepingBaby";

const BUBBLES = [
  { icon: "heart-fill", tone: "text-primary", pos: "top-[4%] left-[6%]", delay: "0s" },
  { icon: "stars", tone: "text-peach", pos: "top-[2%] right-[8%]", delay: "1.2s" },
  { icon: "balloon-heart-fill", tone: "text-berry-accent", pos: "bottom-[16%] -left-[2%]", delay: "2.1s" },
  { icon: "moon-stars-fill", tone: "text-peach", pos: "bottom-[4%] right-[6%]", delay: "0.6s" },
  { icon: "music-note-beamed", tone: "text-primary", pos: "top-[44%] -right-[4%]", delay: "1.7s" },
];

/** Glowing "womb" orb: breathing gradient halo, pulse rings, a sleeping baby and orbiting icon bubbles. */
export function BabyOrb({ size = "md", bubbles = true }: { size?: "sm" | "md" | "lg"; bubbles?: boolean }) {
  const dims = { sm: "w-36", md: "w-60 sm:w-72", lg: "w-72 sm:w-80 lg:w-[26rem]" }[size];
  const bubble = { sm: "w-9 h-9 text-base", md: "w-12 h-12 text-xl", lg: "w-14 h-14 lg:w-16 lg:h-16 text-2xl" }[size];

  return (
    <div className={`relative aspect-square ${dims} mx-auto`}>
      <span aria-hidden="true" className="absolute inset-[12%] rounded-full bg-rose/50 cl-pulse-ring" />
      <span aria-hidden="true" className="absolute inset-[12%] rounded-full bg-peach/40 cl-pulse-ring" style={{ animationDelay: "1.2s" }} />
      <div aria-hidden="true" className="absolute inset-[8%] rounded-full bg-[radial-gradient(circle_at_35%_30%,var(--color-surface-card)_0%,var(--color-peach-soft)_45%,var(--color-rose)_100%)] cl-breathe cl-soft-shadow" />
      <div aria-hidden="true" className="absolute inset-[20%] rounded-full bg-surface-card/40 border border-surface-card/60" />
      <div className="absolute inset-[6%] flex items-center justify-center">
        <SleepingBaby className="w-full h-full" />
      </div>
      {bubbles &&
        BUBBLES.map((b) => (
          <span key={b.icon} aria-hidden="true" className={`absolute ${b.pos} ${bubble} rounded-full bg-surface-card cl-soft-shadow flex items-center justify-center cl-float-x ${b.tone}`} style={{ animationDelay: b.delay }}>
            <i className={`bi bi-${b.icon}`} />
          </span>
        ))}
    </div>
  );
}
