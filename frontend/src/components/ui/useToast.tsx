"use client";

import { useCallback, useEffect, useState } from "react";
import { Icon } from "./Icon";

/**
 * Tiny toast: `const { toast, node } = useToast()`; render `{node}` once,
 * call `toast("Saved")`, or `toast("Could not save", "error")` for problems.
 */
export function useToast() {
  const [msg, setMsg] = useState<{ text: string; kind: "ok" | "error" } | null>(null);
  const toast = useCallback((text: string, kind: "ok" | "error" = "ok") => setMsg({ text, kind }), []);
  useEffect(() => {
    if (!msg) return;
    const t = setTimeout(() => setMsg(null), msg.kind === "error" ? 6000 : 3500);
    return () => clearTimeout(t);
  }, [msg]);

  const node = msg ? (
    <div
      role={msg.kind === "error" ? "alert" : "status"}
      aria-live={msg.kind === "error" ? "assertive" : "polite"}
      className={`fixed bottom-6 left-1/2 -translate-x-1/2 z-50 max-w-[calc(100vw-2rem)] flex items-center gap-2 px-gutter-md py-3 rounded-full shadow-[0_14px_30px_-14px_var(--color-glow)] ${
        msg.kind === "error" ? "bg-critical text-on-critical" : "bg-dark-wine text-on-dark-wine"
      }`}
    >
      <Icon name={msg.kind === "error" ? "error" : "check_circle"} size={18} />
      <span className="font-label text-label-md">{msg.text}</span>
    </div>
  ) : null;
  return { toast, node };
}
