"use client";

import { animate, motion, MotionConfig, useInView, useMotionValue, useTransform } from "motion/react";
import { useEffect, useRef } from "react";

export const spring = { type: "spring", stiffness: 260, damping: 26, mass: 0.9 } as const;

/** Respect the OS "reduce motion" setting everywhere. */
export function MotionProvider({ children }: { children: React.ReactNode }) {
  return <MotionConfig reducedMotion="user">{children}</MotionConfig>;
}

/** Soft blur-and-rise entrance. `delay` in seconds. */
export function Reveal({
  children,
  delay = 0,
  className = "",
  as = "div",
  style,
}: {
  children: React.ReactNode;
  delay?: number;
  className?: string;
  as?: "div" | "section" | "article" | "li" | "header";
  style?: React.CSSProperties;
}) {
  const M = motion[as];
  return (
    <M
      className={className}
      style={style}
      initial={{ opacity: 0, y: 18, filter: "blur(8px)" }}
      animate={{ opacity: 1, y: 0, filter: "blur(0px)" }}
      transition={{ ...spring, delay, filter: { duration: 0.5, delay } }}
    >
      {children}
    </M>
  );
}

/** Card that lifts on hover and presses on tap. */
export function HoverCard({ children, className = "", delay = 0, as = "article" }: { children: React.ReactNode; className?: string; delay?: number; as?: "div" | "section" | "article" | "li" }) {
  const M = motion[as];
  return (
    <M
      className={className}
      initial={{ opacity: 0, y: 18, filter: "blur(8px)" }}
      animate={{ opacity: 1, y: 0, filter: "blur(0px)" }}
      whileHover={{ y: -4, transition: spring }}
      whileTap={{ scale: 0.985 }}
      transition={{ ...spring, delay, filter: { duration: 0.5, delay } }}
    >
      {children}
    </M>
  );
}

/** Number that counts up when it scrolls into view. */
export function CountUp({ value, decimals = 0, className = "" }: { value: number; decimals?: number; className?: string }) {
  const ref = useRef<HTMLSpanElement>(null);
  const inView = useInView(ref, { once: true });
  const mv = useMotionValue(0);
  const text = useTransform(mv, (v) => v.toFixed(decimals));
  useEffect(() => {
    if (!inView) return;
    const c = animate(mv, value, { duration: 1.4, ease: [0.2, 0, 0, 1] });
    return () => c.stop();
  }, [inView, mv, value]);
  return (
    <motion.span ref={ref} className={className}>
      {text}
    </motion.span>
  );
}

/** Bootstrap icon helper. */
export function BI({ name, className = "", label }: { name: string; className?: string; label?: string }) {
  return <i className={`bi bi-${name} ${className}`} role={label ? "img" : undefined} aria-label={label} aria-hidden={label ? undefined : true} />;
}
