import type { RemoteAudioTrack } from "livekit-client";

const START = 0.2; // seconds of sound kept in hand: the next piece of her voice may come that much later
const MOST = 1.5;
const GAP = 2000; // samples (0.04 s) in one second that came too late and were made up: that is heard as a stutter

/**
 * Keeps CareLine's voice whole on a weak network: whenever pieces of it come too late, a little more sound is kept in hand
 * from then on. All tracks get the same delay, or the typing would be heard before she has finished her sentence.
 */
export function steadySound() {
  const tracks: RemoteAudioTrack[] = [];
  let delay = START;
  let before = 0;

  const apply = (track: RemoteAudioTrack) => {
    const receiver = track.receiver as (RTCRtpReceiver & { jitterBufferTarget?: number | null }) | undefined;
    if (receiver && "jitterBufferTarget" in receiver) receiver.jitterBufferTarget = delay * 1000;
    else track.setPlayoutDelay(delay);
  };

  const timer = setInterval(async () => {
    const stats = await Promise.all(tracks.map((t) => t.getReceiverStats().catch(() => undefined)));
    const madeUp = stats.reduce((n, s) => n + (s?.concealedSamples ?? 0) - (s?.silentConcealedSamples ?? 0), 0);
    if (madeUp - before > GAP && delay < MOST) {
      delay = Math.min(MOST, delay + 0.3);
      tracks.forEach(apply);
    }
    before = madeUp;
  }, 1000);

  return {
    add: (track: RemoteAudioTrack) => {
      tracks.push(track);
      apply(track);
    },
    stop: () => clearInterval(timer),
  };
}
