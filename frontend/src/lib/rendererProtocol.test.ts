import { describe, expect, it } from 'vitest';
import { localReplayHold, rendererInit, rendererState } from './rendererProtocol';

describe('renderer protocol', () => {
  it('keeps names scoped by team and slot independently of roster order', () => {
    const names = { red: { p2: 'Аня', p1: 'Саша' }, blue: { p1: 'Ася' } };
    expect(rendererInit('g', 'slug', 'training_match', 'r', names).payload.playerNames).toEqual(names);
    expect(rendererInit('g', 'slug', 'single_task', 'r').payload).not.toHaveProperty('playerNames');
  });

  it('gives the renderer the entire recorded transition at the selected speed', () => {
    for (const [extra, speed] of [[1020, 1], [1700, 2], [2000, 0.5]]) {
      const ms = (180 + extra) / speed;
      const frame = { replay_hold_ms: extra };
      const shared = rendererState(12, 'running', frame, ms);
      expect(shared.payload.motion).toEqual({ duration_ms: ms });
      const local = rendererState(12, 'running', frame, ms, 180);
      expect(local.payload.motion).toEqual({ duration_ms: ms, local_scale: 1 / speed });
      expect(rendererState(12, 'running', frame, 0, 180).payload.motion).toEqual({ duration_ms: 0 });
    }
  });

  it('keeps the normal animation cap without a valid hold', () => {
    for (const frame of [{}, { replay_hold_ms: 2001 }, { replay_hold_ms: '300' }]) {
      expect(rendererState(0, 'running', frame, 1000).payload.motion.duration_ms).toBe(500);
    }
  });

  it('accepts timing hints only for the current tick of a local replay', () => {
    const hint = { tick: 9, replay_hold_ms: 1020 };
    expect(localReplayHold(hint, 9, true)).toBe(1020);
    expect(localReplayHold(hint, 8, true)).toBe(0);
    expect(localReplayHold(hint, 9, false)).toBe(0);
    expect(localReplayHold({ ...hint, replay_hold_ms: 2001 }, 9, true)).toBe(0);
  });
});
