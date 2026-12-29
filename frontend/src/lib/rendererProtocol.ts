import { gameProfile } from './gameProfile';
import { replayHold } from './replayTiming';

export function rendererUrl(url?: string | null) {
  const relative = url?.trim() ?? '';
  return relative.startsWith('/api/v1/renderers/') ? relative : '';
}

export function rendererInit(
  gameId: string,
  gameSlug: string,
  mode: string,
  runId: string | null,
  playerNames?: Record<string, Record<string, string>>,
) {
  return {
    type: 'agp.renderer.init',
    payload: { gameId, gameSlug, mode, runId, presentation: gameProfile(gameSlug).renderer, ...(playerNames && { playerNames }) },
  };
}

export function rendererState(
  tick: number,
  phase: string,
  frame: unknown,
  motionMs: number,
  localFrameMs?: number,
) {
  const hold = replayHold(frame);
  const localScale = localFrameMs && motionMs > 0 ? motionMs / (localFrameMs + hold) : 0;
  return {
    type: 'agp.renderer.state',
    // Games that reserve extra time can animate the entire interval, including at 0.5×.
    payload: {
      tick, phase, frame,
      motion: {
        duration_ms: hold ? motionMs : Math.min(500, motionMs),
        ...(localScale && { local_scale: localScale }),
      },
    },
  };
}

/** Only an unsynchronised replay may extend the current frame of an old recording. */
export function localReplayHold(payload: unknown, tick: number, localPlayback: boolean): number {
  if (!localPlayback || !payload || typeof payload !== 'object' ||
      !('tick' in payload) || payload.tick !== tick) return 0;
  return replayHold(payload);
}
