"use client";

import { RemoteAudioTrack, Room, RoomEvent, setLogLevel } from "livekit-client";
import { useEffect, useRef, useState } from "react";
import type { CallPass } from "@/lib/api/actions";
import { errorMessage } from "@/lib/api/errors";
import { steadySound } from "./steadySound";

// The library logs every normal hang-up as an error. Real problems are shown to her on the screen instead.
setLogLevel("silent");

export type CallState = "connecting" | "talking" | "ended" | "error";
export interface CallLine {
  id: string;
  mine: boolean;
  text: string;
}

/**
 * Connects this browser's microphone and speaker to the CareLine assistant.
 * `join` answers the ringing call, or starts one, and returns the pass for it. It must stay the same function.
 */
export function useCareLineCall(join: () => Promise<CallPass>) {
  const room = useRef<Room | null>(null);
  const [state, setState] = useState<CallState>("connecting");
  const [error, setError] = useState("");
  const [lines, setLines] = useState<CallLine[]>([]);
  const [muted, setMuted] = useState(false);

  useEffect(() => {
    let live = true;
    let noAgent: ReturnType<typeof setTimeout> | undefined;
    const sounds: HTMLMediaElement[] = [];
    const steady = steadySound();
    const r = new Room();
    room.current = r;
    const stop = (next: CallState, message = "") => {
      if (!live) return;
      live = false;
      clearTimeout(noAgent);
      steady.stop();
      setError(message);
      setState(next);
      void r.disconnect();
    };

    r.on(RoomEvent.TrackSubscribed, (track) => {
      if (!(track instanceof RemoteAudioTrack)) return;
      steady.add(track);
      const el = track.attach();
      sounds.push(el);
      document.body.append(el);
      clearTimeout(noAgent);
      if (live) setState("talking");
    });
    r.on(RoomEvent.ParticipantDisconnected, () => stop("ended")); // the assistant said goodbye
    r.on(RoomEvent.Disconnected, () => stop("ended"));
    // Live captions: each spoken line grows as the words arrive.
    r.registerTextStreamHandler("lk.transcription", async (reader, from) => {
      const mine = from.identity === r.localParticipant.identity;
      const id = `${from.identity}|${reader.info.attributes?.["lk.segment_id"] ?? reader.info.id}`;
      let text = "";
      try {
        for await (const chunk of reader) {
          text += chunk;
          const line = { id, mine, text };
          setLines((all) => (all.some((l) => l.id === id) ? all.map((l) => (l.id === id ? line : l)) : [...all, line]));
        }
      } catch {
        /* the call ended in the middle of a sentence */
      }
    });

    const start = async () => {
      // Ask for the microphone first: without it, the call must not be answered.
      try {
        (await navigator.mediaDevices.getUserMedia({ audio: true })).getTracks().forEach((t) => t.stop());
      } catch {
        return stop("error", window.isSecureContext
          ? "Please allow the microphone for this page, then answer again."
          : "Browsers give the microphone only to a secure page (https, or localhost on the computer). Please answer there.");
      }
      if (!live) return;
      try {
        const pass = await join();
        if (!live) return;
        await r.connect(pass.url, pass.token);
        await r.localParticipant.setMicrophoneEnabled(true);
        // On LiveKit's server the assistant may first have to wake up.
        noAgent = setTimeout(() => stop("error", "CareLine did not join the call. The voice agent may not be running."), 35000);
        if (sounds.length) clearTimeout(noAgent);
      } catch (e) {
        stop("error", errorMessage(e));
      }
    };
    // Deferred, so React's development double-run of effects answers only once.
    const t = setTimeout(start, 0);
    return () => {
      live = false;
      clearTimeout(t);
      clearTimeout(noAgent);
      steady.stop();
      sounds.forEach((el) => el.remove());
      void r.disconnect();
    };
  }, [join]);

  return {
    state,
    error,
    lines,
    muted,
    toggleMute: async () => {
      await room.current?.localParticipant.setMicrophoneEnabled(muted);
      setMuted(!muted);
    },
    hangUp: () => room.current?.disconnect(),
  };
}
