"use client";

import { AnimatePresence, motion } from "motion/react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { phoneLogout } from "@/lib/api/actions";

/**
 * Round "me" button with a small menu: My information, Help, Sign out.
 * Used in the desktop top navigation and the phone top bar.
 */
export function AccountMenu({ align = "right" }: { align?: "right" | "left" }) {
  const router = useRouter();
  const [open, setOpen] = useState(false);
  const [leaving, setLeaving] = useState(false);
  const box = useRef<HTMLDivElement>(null);

  // Close on Escape or a tap outside.
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    const onDown = (e: PointerEvent) => !box.current?.contains(e.target as Node) && setOpen(false);
    document.addEventListener("keydown", onKey);
    document.addEventListener("pointerdown", onDown);
    return () => {
      document.removeEventListener("keydown", onKey);
      document.removeEventListener("pointerdown", onDown);
    };
  }, [open]);

  const signOut = async () => {
    setLeaving(true);
    try {
      await phoneLogout("mother");
    } catch {
      /* already signed out */
    }
    router.replace("/mother/login");
    router.refresh();
  };

  const item = "flex items-center gap-3 w-full rounded-[18px] px-3 py-2.5 text-left font-label text-label-lg transition-colors";

  return (
    <div ref={box} className="relative">
      <motion.button
        type="button"
        onClick={() => setOpen((v) => !v)}
        aria-haspopup="menu"
        aria-expanded={open}
        aria-label="Account menu"
        whileTap={{ scale: 0.94 }}
        className={`w-11 h-11 rounded-full flex items-center justify-center text-lg transition-colors cl-soft-shadow border border-outline-variant/60 ${open ? "bg-primary text-on-primary" : "bg-peach text-on-peach hover:bg-peach/80"}`}
      >
        <i className="bi bi-person-fill" aria-hidden="true" />
      </motion.button>

      <AnimatePresence>
        {open && (
          <motion.div
            role="menu"
            initial={{ opacity: 0, y: -6, scale: 0.96 }}
            animate={{ opacity: 1, y: 0, scale: 1 }}
            exit={{ opacity: 0, y: -6, scale: 0.96 }}
            transition={{ type: "spring", stiffness: 420, damping: 30 }}
            className={`absolute top-[calc(100%+0.5rem)] z-50 w-60 rounded-[24px] bg-surface-card p-1.5 cl-soft-shadow border border-outline-variant/70 ${align === "right" ? "right-0 origin-top-right" : "left-0 origin-top-left"}`}
          >
            <Link role="menuitem" href="/mother/my-info" onClick={() => setOpen(false)} className={`${item} text-on-surface hover:bg-rose-soft`}>
              <i className="bi bi-person-heart text-primary text-lg" aria-hidden="true" />
              My information
            </Link>
            <Link role="menuitem" href="/mother/support" onClick={() => setOpen(false)} className={`${item} text-on-surface hover:bg-rose-soft`}>
              <i className="bi bi-headset text-primary text-lg" aria-hidden="true" />
              Help &amp; support
            </Link>
            <div className="my-1 h-px bg-outline-variant/70" role="separator" />
            <button role="menuitem" type="button" onClick={signOut} disabled={leaving} className={`${item} text-critical hover:bg-critical-container/60 disabled:opacity-60`}>
              <i className={`bi ${leaving ? "bi-hourglass-split" : "bi-box-arrow-right"} text-lg`} aria-hidden="true" />
              {leaving ? "Signing out…" : "Sign out"}
            </button>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}
