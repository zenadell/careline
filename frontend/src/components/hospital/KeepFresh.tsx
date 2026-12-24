"use client";

import { useRouter } from "next/navigation";
import { useEffect } from "react";

/** While her family is being called, the nurse sees each step as it happens. */
export function KeepFresh({ seconds = 4 }: { seconds?: number }) {
  const router = useRouter();
  useEffect(() => {
    const t = setInterval(() => router.refresh(), seconds * 1000);
    return () => clearInterval(t);
  }, [router, seconds]);
  return (
    <p role="status" className="flex items-center gap-2 font-label text-label-sm text-on-warning-container">
      <span aria-hidden="true" className="w-2 h-2 rounded-full bg-warning animate-pulse" /> Happening now
    </p>
  );
}
