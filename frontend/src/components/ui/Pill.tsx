import type { Tone } from "@/lib/types";

const toneClasses: Record<Tone, { box: string; dot: string | null }> = {
  critical: { box: "bg-critical-container text-on-critical-container", dot: "bg-critical" },
  warning: { box: "bg-warning-container text-on-warning-container", dot: "bg-warning" },
  success: { box: "bg-success-container text-on-success-container", dot: "bg-success" },
  info: { box: "bg-soft-blush text-on-soft-blush", dot: null },
  neutral: { box: "bg-surface-subtle text-on-surface", dot: null },
};

/** Status pill. Colour is always paired with a text label (never colour alone). */
export function Pill({
  tone,
  children,
  dot = true,
  className = "",
}: {
  tone: Tone;
  children: React.ReactNode;
  dot?: boolean;
  className?: string;
}) {
  const t = toneClasses[tone];
  return (
    <span className={`inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full font-label text-label-sm ${t.box} ${className}`}>
      {dot && t.dot && <span aria-hidden="true" className={`w-1.5 h-1.5 rounded-full ${t.dot}`} />}
      {children}
    </span>
  );
}

/** Text colour for status copy (e.g. "Unacknowledged"). */
export const toneText: Record<Tone, string> = {
  critical: "text-on-critical-container",
  warning: "text-on-warning-container",
  success: "text-on-success-container",
  info: "text-primary",
  neutral: "text-text-secondary",
};
