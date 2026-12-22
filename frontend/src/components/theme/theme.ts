"use client";

import { useSyncExternalStore } from "react";

export type ThemeChoice = "system" | "light" | "dark";
const KEY = "careline-theme";
const EVENT = "careline-theme";

const media = () => window.matchMedia("(prefers-color-scheme: dark)");

export function readChoice(): ThemeChoice {
  const v = localStorage.getItem(KEY);
  // Light is the default; dark or "match my device" only when the user picks it.
  return v === "dark" || v === "system" ? v : "light";
}

export function resolve(choice: ThemeChoice): "light" | "dark" {
  return choice === "system" ? (media().matches ? "dark" : "light") : choice;
}

function apply(choice: ThemeChoice) {
  document.documentElement.classList.toggle("dark", resolve(choice) === "dark");
}

function subscribe(cb: () => void) {
  const onSystem = () => {
    if (readChoice() === "system") apply("system"); // follow the device live in Auto mode
    cb();
  };
  const m = media();
  m.addEventListener("change", onSystem);
  window.addEventListener(EVENT, cb);
  window.addEventListener("storage", cb);
  return () => {
    m.removeEventListener("change", onSystem);
    window.removeEventListener(EVENT, cb);
    window.removeEventListener("storage", cb);
  };
}

export function useThemeChoice(): ThemeChoice {
  return useSyncExternalStore(subscribe, readChoice, () => "light");
}

/** Change theme with a circular reveal that grows from (x, y). */
export function setTheme(choice: ThemeChoice, origin?: { x: number; y: number }) {
  const commit = () => {
    if (choice === "light") localStorage.removeItem(KEY);
    else localStorage.setItem(KEY, choice);
    apply(choice);
    window.dispatchEvent(new Event(EVENT));
  };
  const changes = resolve(choice) !== (document.documentElement.classList.contains("dark") ? "dark" : "light");
  const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const doc = document as Document & { startViewTransition?: (cb: () => void) => { ready: Promise<void> } };
  if (!changes || reduce || !doc.startViewTransition || !origin) return commit();

  const t = doc.startViewTransition(commit);
  const r = Math.hypot(Math.max(origin.x, innerWidth - origin.x), Math.max(origin.y, innerHeight - origin.y));
  t.ready.then(() => {
    document.documentElement.animate(
      { clipPath: [`circle(0px at ${origin.x}px ${origin.y}px)`, `circle(${r}px at ${origin.x}px ${origin.y}px)`] },
      { duration: 650, easing: "cubic-bezier(0.2, 0, 0, 1)", pseudoElement: "::view-transition-new(root)" },
    );
  });
}

