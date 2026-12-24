"use client";

import { PregnancyForm } from "@/components/ui/PregnancyForm";
import { tellMyPregnancy } from "@/lib/api/actions";
import { SoftCard } from "./MobileFrame";

/** The first thing she sees after making her own account: without this date CareLine cannot plan her calls and visits. */
export function TellPregnancy() {
  return (
    <SoftCard delay={0.08} className="flex flex-col gap-gutter-md">
      <div>
        <h2 className="font-headline text-headline-md text-dark-wine">When is your baby due?</h2>
        <p className="text-body-md text-text-secondary">Then we can plan your check-in calls and your clinic visits.</p>
      </div>
      <PregnancyForm
        onSave={tellMyPregnancy}
        words={{ due: "The day my baby is due", period: "The first day of my last period", born: "My baby is already born, on" }}
      />
    </SoftCard>
  );
}
