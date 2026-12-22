"use client";

import { animate, AnimatePresence, motion, useInView, useMotionValue, useTransform } from "motion/react";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { spring } from "@/components/motion/Motion";
import { Icon } from "@/components/ui/Icon";

const ease = [0.2, 0, 0, 1] as const;

/* ---------- Numbers ---------- */

/** Animated whole number with thousands separators; counts up once visible. */
export function Num({ value, className = "", suffix = "" }: { value: number; className?: string; suffix?: string }) {
  const ref = useRef<HTMLSpanElement>(null);
  const inView = useInView(ref, { once: true });
  const mv = useMotionValue(0);
  const text = useTransform(mv, (v) => `${Math.round(v).toLocaleString("en-GB")}${suffix}`);
  useEffect(() => {
    if (!inView) return;
    const c = animate(mv, value, { duration: 1.2, ease });
    return () => c.stop();
  }, [inView, mv, value]);
  return (
    <motion.span ref={ref} className={`tabular-nums ${className}`}>
      {text}
    </motion.span>
  );
}

/* ---------- Chips & headers ---------- */

export type ChipTone = "up" | "down" | "neutral" | "alert";

/** Small rounded trend/status chip, e.g. "+12,4%" in green. */
export function Chip({ tone = "neutral", children, onHero = false }: { tone?: ChipTone; children: React.ReactNode; onHero?: boolean }) {
  const cls = onHero
    ? "bg-white/18 text-white"
    : {
        up: "bg-success-container text-on-success-container",
        down: "bg-critical-container text-on-critical-container",
        alert: "bg-critical text-on-critical",
        neutral: "bg-soft-blush text-on-soft-blush",
      }[tone];
  const icon = tone === "up" ? "trending_up" : tone === "down" ? "trending_down" : null;
  return (
    <span className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-label tabular-nums whitespace-nowrap ${cls}`}>
      {icon && <Icon name={icon} size={14} />}
      {children}
    </span>
  );
}

export function CardHeader({ title, subtitle, right }: { title: string; subtitle?: string; right?: React.ReactNode }) {
  return (
    <header className="flex flex-wrap items-start justify-between gap-x-3 gap-y-2">
      <div className="min-w-0">
        <h2 className="font-headline text-[17px] leading-6 sm:text-headline-md text-on-surface">{title}</h2>
        {subtitle && <p className="text-body-sm text-text-secondary">{subtitle}</p>}
      </div>
      {right}
    </header>
  );
}

/** Pill-shaped segmented control, like the template's "This year ⌄" switch. */
export function Segmented<T extends string>({ value, options, onChange, label }: { value: T; options: { value: T; label: string }[]; onChange: (v: T) => void; label: string }) {
  return (
    <div role="radiogroup" aria-label={label} className="relative inline-flex max-w-full overflow-x-auto [scrollbar-width:none] rounded-full border border-outline-variant bg-surface-card p-0.5">
      {options.map((o) => (
        <button
          key={o.value}
          type="button"
          role="radio"
          aria-checked={value === o.value}
          onClick={() => onChange(o.value)}
          className={`relative shrink-0 whitespace-nowrap px-3 py-1 rounded-full text-label-md font-label transition-colors ${value === o.value ? "text-on-primary" : "text-text-secondary hover:text-primary"}`}
        >
          {value === o.value && <motion.span layoutId={`seg-${label}`} transition={spring} className="absolute inset-0 rounded-full bg-primary" />}
          <span className="relative">{o.label}</span>
        </button>
      ))}
    </div>
  );
}

/* ---------- Stat card ---------- */

/** KPI tile: icon square + chip on top, label, big number with a short caption. */
export function StatCard({
  icon,
  label,
  value,
  caption,
  chip,
  hero = false,
  href,
  delay = 0,
}: {
  icon: string;
  label: string;
  value: number;
  caption?: string;
  chip?: { text: string; tone: ChipTone };
  hero?: boolean;
  href?: string;
  delay?: number;
}) {
  const body = (
    <>
      <div className="flex items-start justify-between gap-2 min-w-0">
        <span className={hero ? "inline-flex w-11 h-11 rounded-[14px] bg-white text-primary items-center justify-center shadow-sm" : "cl-icon-tile text-on-surface"}>
          <Icon name={icon} size={22} />
        </span>
        {chip && (
          <Chip tone={chip.tone} onHero={hero}>
            {chip.text}
          </Chip>
        )}
      </div>
      <div className="mt-auto pt-5">
        <p className={`font-label text-label-lg ${hero ? "text-white/85" : "text-on-surface"}`}>{label}</p>
        <div className="mt-1 flex flex-wrap items-end gap-x-2.5 gap-y-0.5">
          <Num value={value} className={`font-headline font-extrabold text-[34px] leading-[38px] tracking-tight ${hero ? "text-white" : "text-on-surface"}`} />
          {caption && <span className={`pb-1 text-body-sm leading-tight max-w-[9rem] ${hero ? "text-white/75" : "text-text-secondary"}`}>{caption}</span>}
        </div>
      </div>
    </>
  );
  const cls = `group h-full min-h-[172px] p-5 flex flex-col ${hero ? "cl-card-hero" : "cl-card"}`;
  return (
    <motion.div
      initial={{ opacity: 0, y: 16, scale: 0.98 }}
      animate={{ opacity: 1, y: 0, scale: 1 }}
      whileHover={{ y: -4 }}
      transition={{ ...spring, delay }}
      className="h-full"
    >
      {href ? (
        <Link href={href} className={`${cls} outline-offset-4`}>
          {body}
        </Link>
      ) : (
        <div className={cls}>{body}</div>
      )}
    </motion.div>
  );
}

/* ---------- Paired bar chart ---------- */

export interface BarDatum {
  label: string;
  a: number;
  b: number;
  highlight?: boolean;
}

function niceMax(n: number) {
  if (n <= 4) return 4;
  const pow = 10 ** Math.floor(Math.log10(n));
  const step = [1, 2, 2.5, 5, 10].find((s) => s * pow * 4 >= n) ?? 10;
  return step * pow * 4;
}

/** Two bars per group (grey = a, wine = b) with an animated grow-in and a dark hover tooltip. */
export function PairedBars({ data, aLabel, bLabel, unit = "" }: { data: BarDatum[]; aLabel: string; bLabel: string; unit?: string }) {
  const [hover, setHover] = useState<number | null>(null);
  const max = niceMax(Math.max(1, ...data.flatMap((d) => [d.a, d.b])));
  const ticks = [4, 3, 2, 1, 0].map((i) => (max / 4) * i);
  const fmt = (n: number) => (n >= 1000 ? `${(n / 1000).toFixed(n % 1000 ? 1 : 0)}K` : String(n));

  return (
    <div className="flex flex-col gap-3">
      <div className="flex items-center gap-4 text-body-sm text-text-secondary">
        <span className="inline-flex items-center gap-1.5">
          <span className="w-2.5 h-2.5 rounded-full bg-outline" /> {aLabel}
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="w-2.5 h-2.5 rounded-full bg-primary" /> {bLabel}
        </span>
      </div>
      <div className="relative flex gap-3" role="img" aria-label={`${aLabel} and ${bLabel}: ${data.map((d) => `${d.label} ${d.a} and ${d.b}`).join("; ")}`}>
        <div className="flex flex-col justify-between h-56 pb-6 text-[11px] text-text-secondary tabular-nums text-right w-7 shrink-0">
          {ticks.map((t) => (
            <span key={t}>{fmt(t)}</span>
          ))}
        </div>
        <div className="relative flex-1">
          <div className="absolute inset-x-0 top-1.5 bottom-6 flex flex-col justify-between pointer-events-none">
            {ticks.map((t) => (
              <span key={t} className="border-t border-dashed border-outline-variant" />
            ))}
          </div>
          <div className="relative h-56 grid items-end gap-0.5 sm:gap-2" style={{ gridTemplateColumns: `repeat(${data.length}, minmax(0, 1fr))` }}>
            {data.map((d, i) => (
              <div
                key={d.label}
                className="relative h-full flex flex-col justify-end items-center"
                onMouseEnter={() => setHover(i)}
                onMouseLeave={() => setHover(null)}
                onFocus={() => setHover(i)}
                onBlur={() => setHover(null)}
                tabIndex={0}
              >
                <div className="flex items-end justify-center gap-0.5 sm:gap-1.5 w-full h-[calc(100%-1.5rem)]">
                  {[d.a, d.b].map((v, k) => (
                    <motion.span
                      key={k}
                      initial={{ height: 0 }}
                      animate={{ height: `${Math.max(v ? 3 : 0, (v / max) * 100)}%` }}
                      transition={{ duration: 0.9, ease, delay: 0.15 + i * 0.05 + k * 0.04 }}
                      className={`w-full max-w-[22px] rounded-full transition-opacity ${k === 0 ? "bg-outline/80" : d.highlight ? "bg-berry-accent" : "bg-primary"} ${hover !== null && hover !== i ? "opacity-40" : ""}`}
                    />
                  ))}
                </div>
                <span className={`h-6 pt-2 w-full truncate text-center text-[10px] sm:text-[11px] font-label ${d.highlight ? "text-primary" : "text-text-secondary"} ${data.length > 6 && i % 2 === 1 && !d.highlight ? "max-sm:invisible" : ""}`}>{d.label}</span>
                <AnimatePresence>
                  {hover === i && (
                    <motion.div
                      initial={{ opacity: 0, y: 6, scale: 0.95 }}
                      animate={{ opacity: 1, y: 0, scale: 1 }}
                      exit={{ opacity: 0, y: 6, scale: 0.95 }}
                      transition={{ duration: 0.16 }}
                      className={`absolute bottom-[calc(100%-0.5rem)] z-10 ${i === 0 ? "left-0" : i === data.length - 1 ? "right-0" : ""} rounded-2xl bg-[#1d0a11] text-white px-3 py-2 shadow-xl whitespace-nowrap pointer-events-none`}
                    >
                      <p className="flex items-center gap-2 text-label-md font-label">
                        <span className="w-2 h-2 rounded-full bg-white/60" /> {d.a.toLocaleString("en-GB")} <span className="text-white/60 font-normal">{aLabel.toLowerCase()}{unit}</span>
                      </p>
                      <p className="flex items-center gap-2 text-label-md font-label">
                        <span className="w-2 h-2 rounded-full bg-[#e08aa3]" /> {d.b.toLocaleString("en-GB")} <span className="text-white/60 font-normal">{bLabel.toLowerCase()}{unit}</span>
                      </p>
                      <span className="absolute left-1/2 -bottom-1 w-2 h-2 -translate-x-1/2 rotate-45 bg-[#1d0a11]" />
                    </motion.div>
                  )}
                </AnimatePresence>
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}

/* ---------- Concentric ring chart ---------- */

const RING_COLORS = ["var(--color-primary)", "var(--color-berry-accent)", "#e8899f", "var(--color-peach)"];

export interface RingRow {
  label: string;
  value: number;
  icon: string;
  chip?: { text: string; tone: ChipTone };
}

/** Three-quarter rings (one per row), the total in the open corner, and a legend list. */
export function RingStat({ total, totalLabel, chip, rows }: { total: number; totalLabel: string; chip?: { text: string; tone: ChipTone }; rows: RingRow[] }) {
  const max = Math.max(1, ...rows.map((r) => r.value));
  const size = 220;
  const c = size / 2;
  const width = 13;
  const gap = 6;
  return (
    <div className="flex flex-col gap-4">
      <div className="relative mx-auto w-full max-w-[220px] aspect-square">
        <svg className="w-full h-full" viewBox={`0 0 ${size} ${size}`} aria-hidden="true">
          {rows.slice(0, 4).map((r, i) => {
            const radius = c - width / 2 - i * (width + gap);
            const frac = r.value / max;
            return (
              <g key={r.label}>
                <circle cx={c} cy={c} r={radius} fill="none" stroke="var(--color-surface-subtle)" strokeWidth={width} strokeLinecap="round" pathLength={1} strokeDasharray="0.75 1" />
                <motion.circle
                  cx={c}
                  cy={c}
                  r={radius}
                  fill="none"
                  stroke={RING_COLORS[i]}
                  strokeWidth={width}
                  strokeLinecap="round"
                  pathLength={1}
                  initial={{ strokeDasharray: "0 1" }}
                  animate={{ strokeDasharray: `${Math.max(0.001, 0.75 * frac)} 1` }}
                  transition={{ duration: 1.3, ease, delay: 0.2 + i * 0.12 }}
                />
              </g>
            );
          })}
        </svg>
        <div className="absolute right-0 top-0 text-left w-[47%] flex flex-col items-start gap-1">
          <Num value={total} className="font-headline font-extrabold text-[26px] leading-7 sm:text-[30px] sm:leading-8 text-on-surface" />
          <span className="text-body-sm text-text-secondary leading-tight">{totalLabel}</span>
          {chip && (
            <span>
              <Chip tone={chip.tone}>{chip.text}</Chip>
            </span>
          )}
        </div>
      </div>
      <ul className="flex flex-col gap-2.5">
        {rows.map((r, i) => (
          <motion.li key={r.label} initial={{ opacity: 0, x: -8 }} animate={{ opacity: 1, x: 0 }} transition={{ ...spring, delay: 0.3 + i * 0.06 }} className="flex items-center gap-3">
            <span className="w-8 h-8 rounded-xl flex items-center justify-center text-white shrink-0" style={{ background: RING_COLORS[i] ?? "var(--color-outline)" }}>
              <Icon name={r.icon} size={18} />
            </span>
            <span className="flex-1 min-w-0 truncate font-label text-label-lg text-on-surface">{r.label}</span>
            <Num value={r.value} className="font-headline text-headline-sm text-on-surface" />
            {r.chip && <Chip tone={r.chip.tone}>{r.chip.text}</Chip>}
          </motion.li>
        ))}
      </ul>
    </div>
  );
}

/* ---------- Bubble cluster ---------- */

const BUBBLE_SLOTS = [
  { x: 62, y: 40, bg: "var(--color-primary)" },
  { x: 33, y: 64, bg: "var(--color-berry-accent)" },
  { x: 30, y: 30, bg: "#e8899f" },
  { x: 66, y: 76, bg: "#c9567a" },
];

/** Overlapping bubbles sized by value, with a labelled progress list beside them. */
export function BubbleCluster({ items }: { items: { label: string; short: string; value: number }[] }) {
  const top = [...items].sort((a, b) => b.value - a.value).slice(0, 4);
  const max = Math.max(1, ...top.map((t) => t.value));
  const total = Math.max(1, items.reduce((n, i) => n + i.value, 0));
  return (
    <div className="grid grid-cols-1 min-[380px]:grid-cols-[minmax(0,1.1fr)_minmax(0,1fr)] gap-4 items-center">
      <div className="relative aspect-square w-full max-w-[220px] mx-auto">
        {top.map((t, i) => {
          const d = 34 + 46 * Math.sqrt(t.value / max); // % of the box
          const s = BUBBLE_SLOTS[i];
          return (
            <motion.div
              key={t.label}
              initial={{ scale: 0, opacity: 0 }}
              animate={{ scale: 1, opacity: 1 }}
              whileHover={{ scale: 1.08, zIndex: 10 }}
              transition={{ type: "spring", stiffness: 300, damping: 18, delay: 0.25 + i * 0.12 }}
              className="absolute rounded-full flex items-center justify-center text-white font-headline text-headline-sm border-2 border-surface-card shadow-[0_12px_24px_-12px_var(--color-glow)]"
              style={{ width: `${d}%`, height: `${d}%`, left: `${s.x - d / 2}%`, top: `${s.y - d / 2}%`, background: s.bg, zIndex: 4 - i }}
              title={`${t.label}: ${t.value}`}
            >
              <span className="tabular-nums">{t.value.toLocaleString("en-GB")}</span>
            </motion.div>
          );
        })}
        {top.length === 0 && <p className="absolute inset-0 flex items-center justify-center text-body-sm text-text-secondary">No data yet</p>}
      </div>
      <ul className="flex flex-col gap-3">
        {top.map((t, i) => (
          <li key={t.label} className="flex flex-col gap-1">
            <span className="flex items-center gap-2">
              <span className="w-6 h-6 rounded-full text-[10px] font-label text-white flex items-center justify-center uppercase" style={{ background: BUBBLE_SLOTS[i].bg }}>
                {t.short}
              </span>
              <span className="font-label text-label-md text-on-surface truncate">{t.label}</span>
            </span>
            <span className="h-1.5 rounded-full bg-surface-subtle overflow-hidden ml-8">
              <motion.span
                className="block h-full rounded-full"
                style={{ background: BUBBLE_SLOTS[i].bg }}
                initial={{ width: 0 }}
                animate={{ width: `${(t.value / total) * 100}%` }}
                transition={{ duration: 1, ease, delay: 0.4 + i * 0.1 }}
              />
            </span>
          </li>
        ))}
      </ul>
    </div>
  );
}

/* ---------- Simple helpers ---------- */

/** Card wrapper with an entrance animation. */
export function Card({ children, className = "", delay = 0, as = "section" }: { children: React.ReactNode; className?: string; delay?: number; as?: "section" | "article" | "div" }) {
  const M = motion[as];
  return (
    <M initial={{ opacity: 0, y: 18 }} animate={{ opacity: 1, y: 0 }} transition={{ ...spring, delay }} className={`cl-card p-5 sm:p-6 ${className}`}>
      {children}
    </M>
  );
}

/** Coloured status dot with label, for health lists. */
export function StatusDot({ ok, label }: { ok: boolean; label: string }) {
  return (
    <span className={`inline-flex items-center gap-1.5 font-label text-label-md ${ok ? "text-on-success-container" : "text-on-critical-container"}`}>
      <span className="relative flex w-2 h-2">
        {ok && <span className="absolute inset-0 rounded-full bg-success animate-ping opacity-50" />}
        <span className={`relative w-2 h-2 rounded-full ${ok ? "bg-success" : "bg-critical"}`} />
      </span>
      {label}
    </span>
  );
}
