"use client";

import { useState } from "react";
import { useToast } from "@/components/ui/useToast";
import { setWhoAnswers } from "@/lib/api/actions";
import type { BWhoAnswers } from "@/lib/api/backend";
import { errorMessage } from "@/lib/api/errors";

const CHOICES: { id: BWhoAnswers; label: string; done: string }[] = [
  { id: "nurse", label: "Nurse first", done: "Calls ring here first. After 20 seconds, or when nobody has this page open, the AI answers." },
  { id: "ai", label: "AI at once", done: "CareLine’s AI answers every call at once." },
];

/** Who picks up when a patient calls. "Nurse only" does not exist: nobody who asks for help may stay unanswered. */
export function WhoAnswers({ now, canChange }: { now: BWhoAnswers; canChange: boolean }) {
  const [chosen, setChosen] = useState(now);
  const { toast, node } = useToast();
  const choose = async (c: (typeof CHOICES)[number]) => {
    const before = chosen;
    setChosen(c.id);
    try {
      await setWhoAnswers(c.id);
      toast(c.done);
    } catch (e) {
      setChosen(before);
      toast(errorMessage(e), "error");
    }
  };
  return (
    <div role="radiogroup" aria-label="Who answers when a patient calls" className="flex flex-wrap items-center gap-2">
      <span className="font-label text-label-md text-on-surface">When a patient calls:</span>
      <span className="inline-flex p-1 rounded-full bg-surface-card border border-outline-variant">
        {CHOICES.map((c) => (
          <button
            key={c.id}
            type="button"
            role="radio"
            aria-checked={chosen === c.id}
            disabled={!canChange}
            onClick={() => void choose(c)}
            className={`px-4 py-1.5 rounded-full font-label text-label-md transition-colors disabled:cursor-default ${chosen === c.id ? "bg-primary text-on-primary" : "text-on-surface hover:bg-soft-blush"}`}
          >
            {c.label}
          </button>
        ))}
      </span>
      {node}
    </div>
  );
}
