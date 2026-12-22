"use client";

import { useEffect, useId } from "react";
import { Icon } from "./Icon";

/** Simple modal dialog. Closes on Escape or backdrop click. */
export function Dialog({
  open,
  title,
  onClose,
  children,
}: {
  open: boolean;
  title: string;
  onClose: () => void;
  children: React.ReactNode;
}) {
  const titleId = useId();
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  if (!open) return null;
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-gutter-md bg-dark-wine/40" onClick={onClose}>
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        onClick={(e) => e.stopPropagation()}
        className="w-full max-w-md bg-surface-card rounded-lg border border-outline-variant p-gutter-lg flex flex-col gap-gutter-md shadow-[0_1px_3px_rgba(74,11,32,0.05)]"
      >
        <header className="flex items-start justify-between gap-2">
          <h2 id={titleId} className="font-headline text-headline-md text-on-surface">
            {title}
          </h2>
          <button type="button" aria-label="Close" onClick={onClose} className="w-8 h-8 rounded border border-outline-variant flex items-center justify-center hover:bg-soft-blush">
            <Icon name="close" size={18} />
          </button>
        </header>
        {children}
      </div>
    </div>
  );
}
