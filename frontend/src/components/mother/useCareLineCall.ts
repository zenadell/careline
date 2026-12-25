"use client";

import { type RemoteParticipant, RemoteAudioTrack, Room, RoomEvent, setLogLevel } from "livekit-client";
import { useEffect, useRef, useState } from "react";
import type { CallPass } from "@/lib/api/actions";
import { errorMessage } from "@/lib/api/errors";
import { clearNotifications } from "./closedRing";
import { holdMusic, readyToRing, ringback } from "./ringing";
import { steadySound } from "./steadySound";

// The library logs every normal hang-up as an error. Real problems are shown to her on the screen instead.
setLogLevel("silent");

/** ringing: she, or the nurse, is on the line already and waits until somebody picks up. */
export type CallState = "connecting" | "ringing" | "talking" | "ended" | "error";
/** Who is at the other end: her, a nurse of her clinic, or CareLine's AI. The backend gives them these names. */
export type Other = "her" | "nurse" | "ai";
const NURSE = "clinic-nurse";
const OTHERS: Record<string, Other> = { "web-caller": "her", [NURSE]: "nurse" };
const AI_LEAVES_WITHIN = 10_000; // ms, after a nurse has come on the call
export interface CallLine {
  id: string;
  mine: boolean;
  text: string;
}

/**
 * Connects this browser's microphone and speaker to a call: with the CareLine assistant, or between a nurse and a patient.
 * `join` answers the ringing call, or starts one, and returns the pass for it. It must stay the same function.
 */
export function useCareLineCall(join: () => Promise<CallPass>) {
  const room = useRef<Room | null>(null);
  const finish = useRef(() => {});
  const [state, setState] = useState<CallState>("connecting");
  const [error, setError] = useState("");
  const [other, setOther] = useState<Other | null>(null);
  const [lines, setLines] = useState<CallLine[]>([]);
  const [muted, setMuted] = useState(false);
  const [handingOver, setHandingOver] = useState(false); // the AI is telling her that the nurse is here
  const [silent, setSilent] = useState(false); // this browser plays no sound before the page is touched

  useEffect(readyToRing, []); // for the music and the ringing they may hear first
  useEffect(() => {
    let live = true;
    let noAgent: ReturnType<typeof setTimeout> | undefined;
    let hold: ReturnType<typeof setTimeout> | undefined;
    let myTurn: ReturnType<typeof setTimeout> | undefined;
    const sounds: HTMLMediaElement[] = [];
    const steady = steadySound();
    let quiet = () => {}; // stops the ringing she hears while she waits
    const r = new Room();
    room.current = r;
    const stop = (next: CallState, message = "") => {
      if (!live) return;
      live = false;
      clearTimeout(noAgent);
      clearTimeout(hold);
      clearTimeout(myTurn);
      quiet();
      steady.stop();
      setHandingOver(false);
      setError(message);
      setState(next);
      void r.disconnect();
    };

    finish.current = () => stop("ended"); // also while it is still connecting

    r.on(RoomEvent.TrackSubscribed, (track, _, from) => {
      if (!(track instanceof RemoteAudioTrack)) return;
      steady.add(track);
      const el = track.attach();
      sounds.push(el);
      document.body.append(el);
      clearTimeout(noAgent);
      clearTimeout(hold);
      quiet();
      if (!live) return;
      setOther(OTHERS[from.identity] ?? "ai");
      setState("talking");
    });
    // Who answers by tapping the notification has not touched the page yet. An open microphone is enough for most browsers.
    r.on(RoomEvent.AudioPlaybackStatusChanged, () => setSilent(!r.canPlaybackAudio));
    const touched = () => void r.startAudio().catch(() => {});
    addEventListener("pointerdown", touched);
    const isAi = (p: RemoteParticipant) => p.isAgent || !(p.identity in OTHERS || /^(sip|phone)/.test(p.identity)); // she may be on an ordinary phone
    const speak = () => {
      if (!live || !myTurn) return;
      clearTimeout(myTurn);
      myTurn = undefined;
      setHandingOver(false);
      void r.localParticipant.setMicrophoneEnabled(true).catch(() => {});
    };
    // They hung up, or the assistant said goodbye. When a nurse has taken over, the assistant leaves and the two of them talk on.
    r.on(RoomEvent.ParticipantDisconnected, () => {
      const left = [...r.remoteParticipants.values()];
      const people = left.filter((p) => !isAi(p));
      if (r.localParticipant.identity === NURSE ? people.length === 0 : left.length === 0) return stop("ended");
      if (people.length === left.length) speak();
    });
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
      void clearNotifications().catch(() => {});
      // Ask for the microphone first: without it, the call must not be answered.
      try {
        (await navigator.mediaDevices.getUserMedia({ audio: true })).getTracks().forEach((t) => t.stop());
      } catch {
        return stop("error", window.isSecureContext
          ? "Your phone did not give CareLine the microphone. Allow it for this page, then try again."
          : "Browsers give the microphone only to a secure page (https, or localhost on the computer). Please answer there.");
      }
      if (!live) return;
      try {
        const pass = await join();
        if (!live) return;
        await r.connect(pass.url, pass.token);
        if (pass.joins && [...r.remoteParticipants.values()].some(isAi)) {
          setHandingOver(true);
          setState("talking");
          myTurn = setTimeout(speak, AI_LEAVES_WITHIN);
        } else await r.localParticipant.setMicrophoneEnabled(true);
        if (!r.canPlaybackAudio) touched();
        if (sounds.length || !live) return;
        if (pass.rings_for) {
          setState("ringing");
          quiet = ringback();
        } else {
          hold = setTimeout(() => (quiet = holdMusic()), 2000);
        }
        // On LiveKit's server the assistant may first have to wake up.
        noAgent = setTimeout(() => stop("error", "CareLine did not join the call. The voice agent may not be running."), ((pass.rings_for ?? 0) + 45) * 1000);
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
      clearTimeout(hold);
      clearTimeout(myTurn);
      removeEventListener("pointerdown", touched);
      quiet();
      steady.stop();
      sounds.forEach((el) => el.remove());
      void r.disconnect();
    };
  }, [join]);

  return {
    state,
    error,
    other,
    lines,
    muted,
    silent,
    handingOver,
    toggleMute: async () => {
      await room.current?.localParticipant.setMicrophoneEnabled(muted);
      setMuted(!muted);
    },
    hangUp: () => finish.current(),
  };
}
