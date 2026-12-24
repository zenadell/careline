"use client";

import { useEffect, useRef, useState } from "react";
import { voiceLabel } from "@/lib/api/map";
import { Icon } from "./Icon";
import { button } from "./button";

let stopOther: (() => void) | null = null; // only one sample plays at a time

/** Plays a few seconds of a CareLine voice (public/voices/<id>.mp3), so it can be heard before it is chosen. */
export function VoiceSample({ voice, iconOnly = false }: { voice: string; iconOnly?: boolean }) {
  const audio = useRef<HTMLAudioElement | null>(null);
  const [playing, setPlaying] = useState(false);
  const stop = () => {
    audio.current?.pause();
    audio.current = null;
    setPlaying(false);
  };
  useEffect(() => () => audio.current?.pause(), []);

  return (
    <button
      type="button"
      aria-label={`${playing ? "Stop" : "Listen to"} ${voiceLabel(voice)}`}
      onClick={() => {
        if (playing) return stop();
        stopOther?.();
        stopOther = stop;
        const a = new Audio(`/voices/${voice}.mp3`);
        audio.current = a;
        a.onended = a.onerror = stop;
        setPlaying(true);
        a.play().catch(stop);
      }}
      className={button.small}
    >
      <Icon name={playing ? "stop" : "volume_up"} size={16} />
      {!iconOnly && (playing ? "Stop" : "Listen")}
    </button>
  );
}
