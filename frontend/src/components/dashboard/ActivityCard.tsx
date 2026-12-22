"use client";

import { useState } from "react";
import { CardHeader, PairedBars, Segmented, type BarDatum } from "./widgets";

/** "Call activity" card with a 7-days / 8-weeks switch. */
export function ActivityCard({ days, weeks }: { days: BarDatum[]; weeks: BarDatum[] }) {
  const [range, setRange] = useState<"days" | "weeks">("days");
  return (
    <div className="flex flex-col gap-4">
      <CardHeader
        title="Call activity"
        subtitle="Check-in calls attempted vs answered"
        right={
          <Segmented
            label="Range"
            value={range}
            onChange={setRange}
            options={[
              { value: "days", label: "7 days" },
              { value: "weeks", label: "8 weeks" },
            ]}
          />
        }
      />
      <PairedBars key={range} data={range === "days" ? days : weeks} aLabel="Attempted" bLabel="Answered" />
    </div>
  );
}
