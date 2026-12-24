"use client";

import { Icon } from "@/components/ui/Icon";
import { button } from "@/components/ui/button";
import { callHerMyself } from "./ClinicPhone";

/** The nurse rings the patient and talks to her in person, without the AI. */
export function CallHerButton({ patientId, name }: { patientId: string; name: string }) {
  return (
    <button type="button" onClick={() => callHerMyself({ id: patientId, name })} className={button.primary}>
      <Icon name="call" size={18} /> Call her myself
    </button>
  );
}
