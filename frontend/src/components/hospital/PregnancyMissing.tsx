"use client";

import { PregnancyForm } from "@/components/ui/PregnancyForm";
import { tellPregnancy } from "@/lib/api/actions";

/** She made her own account and has not said yet how far she is. */
export function PregnancyMissing({ patientId }: { patientId: string }) {
  return (
    <div className="flex flex-col gap-3">
      <p className="text-body-md text-on-surface">Not filled in yet. Her check-in calls and visits are planned from this date.</p>
      <PregnancyForm
        onSave={(kind, day) => tellPregnancy(patientId, kind, day)}
        words={{ due: "Her due date", period: "First day of her last period", born: "Her baby is already born, on" }}
      />
    </div>
  );
}
