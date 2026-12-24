"use client";

import { useEffect, useState } from "react";
import { ring } from "./ringing";

/** The sound of the ringing phone, as long as the ringing screen is open. */
export function RingSound() {
  const [heard, setHeard] = useState(true);
  useEffect(() => ring(setHeard), []);
  if (heard) return null;
  return (
    <p role="status" className="px-gutter-md py-1.5 rounded-full bg-[#F9C79B] text-[#22060F] font-label text-label-md">
      Touch the screen to hear it ring
    </p>
  );
}
