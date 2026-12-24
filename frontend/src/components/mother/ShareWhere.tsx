"use client";

import { useCallback, useEffect, useState } from "react";
import { sharePosition } from "@/lib/api/actions";

/**
 * Lets CareLine know where her phone is during this call, so that it finds the nearest hospital.
 * Nothing is asked by surprise: it is shared by itself only if she allowed it before, or when she pressed "I need help now".
 */
export function ShareWhere({ askNow }: { askNow: boolean }) {
  const [state, setState] = useState<"idle" | "busy" | "shared" | "refused">("idle");

  const share = useCallback(() => {
    if (!("geolocation" in navigator)) return setState("refused");
    setState("busy");
    navigator.geolocation.getCurrentPosition(
      (p) =>
        sharePosition(p.coords.latitude, p.coords.longitude, p.coords.accuracy).then(
          () => setState("shared"),
          () => setState("idle"),
        ),
      () => setState("refused"),
      { enableHighAccuracy: true, timeout: 15000, maximumAge: 60000 },
    );
  }, []);

  useEffect(() => {
    let live = true;
    const allowed = navigator.permissions?.query({ name: "geolocation" }).then(
      (p) => p.state === "granted",
      () => false,
    );
    void Promise.resolve(allowed).then((yes) => {
      if (live && (yes || askNow)) share();
    });
    return () => {
      live = false;
    };
  }, [askNow, share]);

  const text = {
    idle: "Share where I am",
    busy: "Finding where you are…",
    shared: "CareLine knows where you are",
    refused: "Your phone did not share it. Just tell CareLine where you are.",
  }[state];
  return state === "idle" ? (
    <button type="button" onClick={share} className="min-h-11 px-gutter-md rounded-full bg-surface-card text-primary border border-outline-variant/60 font-label text-label-md inline-flex items-center gap-2">
      <i className="bi bi-geo-alt-fill" aria-hidden="true" /> {text}
    </button>
  ) : (
    <p role="status" className="min-h-11 inline-flex items-center gap-2 text-body-sm text-text-secondary">
      <i className={`bi bi-${state === "shared" ? "check-circle-fill text-success" : "geo-alt"}`} aria-hidden="true" /> {text}
    </p>
  );
}
