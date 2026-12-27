/** Extra time for the transition into a frame, in milliseconds at normal speed. */
export function replayHold(frame: unknown): number {
  if (!frame || typeof frame !== 'object' || !('replay_hold_ms' in frame)) return 0;
  const ms = frame.replay_hold_ms;
  return typeof ms === 'number' && Number.isInteger(ms) && ms > 0 && ms <= 2000 ? ms : 0;
}

type FrameHold = [index: number, extra: number];

export function replayHolds(frames: { frame: unknown }[]): FrameHold[] {
  const holds: FrameHold[] = [];
  frames.forEach(({ frame }, i) => {
    const ms = replayHold(frame);
    if (ms) holds.push([i, ms]);
  });
  return holds;
}

/** Mirror ReplayTiming.index_at so late viewers land on the shared playback clock. */
export function replayIndexAt(elapsed: number, interval: number, holds: FrameHold[]): number {
  for (const [index, extra] of holds) {
    if (elapsed < index * interval) break;
    if (elapsed < (index + 1) * interval + extra) return index;
    elapsed -= extra;
  }
  return Math.max(0, Math.floor(elapsed / interval));
}
