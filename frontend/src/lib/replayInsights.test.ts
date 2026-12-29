import { describe, expect, it } from 'vitest';
import { gameProfiles } from './gameProfile';
import { spacedReplayMoments, boundedPreview, frameForTick, readableMetrics, replayMoments, thinReplayMoments } from './replayInsights';
describe('replay analysis', () => {
  it('places legacy winner events after their moves and compile errors at startup', () => {
    const moments = replayMoments([{ type: 'move', turn: 1 }, { type: 'move', turn: 12 }, { type: 'winner', role: 1 }, { type: 'compile_error', message: 'error' }], [{ tick: 0 }, { tick: 12 }]);
    expect(moments.find(m => m.label === 'Победа')?.tick).toBe(12);
    expect(moments.find(m => m.label === 'Ошибка Python')?.tick).toBe(0);
  });
  it('maps event ticks to frames, including sparse and terminal frames', () => {
    const frames = [{ tick: 0 }, { tick: 5 }, { tick: 12 }];
    expect([0, 3, 5, 100].map(t => frameForTick(frames, t))).toEqual([0, 1, 1, 2]);
    expect(frameForTick([], 5)).toBe(0);
  });
  it('keeps errors actionable without treating debug snapshots or prints as game events', () => {
    const moments = replayMoments([{ type: 'debug_snapshot', tick: 1 }, { type: 'bot_print', tick: 2 }, { type: 'bot_error', tick: 4, line: 7, role: 'agent', message: 'NameError' }, { type: 'key', tick: 0 }], [{ tick: 0 }, { tick: 4 }], 'gate_keys_v1');
    expect(moments).toHaveLength(2);
    expect(moments[0].label).toBe('Подобран ключ');
    expect(moments[1]).toMatchObject({ frame: 1, line: 7, role: 'agent', tone: 'error' });
  });
  it('shows only available numeric metrics and bounds large state previews', () => {
    expect(readableMetrics({ keys: 0, score: 25, unknown: 7, turns: null }, 'gate_keys_v1').map(m => m.label)).toEqual(['Ключей с собой', 'Счёт']);
    expect((boundedPreview(Array(40).fill(0)) as unknown[])).toHaveLength(9);
  });
  it('groups consecutive repeated problems while retaining actionable Python errors', () => {
    const moments = replayMoments([{ type: 'blocked_move', tick: 0 }, { type: 'bot_error', tick: 0, line: 2 }, { type: 'blocked_move', tick: 1 }, { type: 'blocked_move', tick: 2 }], [{ tick: 0 }, { tick: 1 }, { tick: 2 }]);
    expect(moments).toHaveLength(2);
    expect(moments[0]).toMatchObject({ tick: 0, endTick: 2, count: 3, frame: 0 });
    expect(moments[1].line).toBe(2);
  });
});

describe('timeline density', () => {
  it('covers the whole timeline and preserves sparse problems', () => {
    const moments = replayMoments(Array.from({ length: 400 }, (_, tick) => ({ type: tick === 277 ? 'crash' : 'food', tick: tick * 2, slot: 'blue' })), [], 'multiplayer_snake_v1');
    const thinned = thinReplayMoments(moments, 20);
    expect(thinned).toHaveLength(20);
    expect(thinned[0].tick).toBe(0);
    expect(thinned.at(-1)?.tick).toBe(798);
    expect(thinned.some(m => m.tick === 554 && m.tone === 'error' && m.role === 'blue')).toBe(true);
  });
});

describe('package-defined replay annotations', () => {
  it('handles a new game without assuming a board, character or type of prize', () => {
    gameProfiles.port_v0 = {
      replay: {
        events: { sailing: 'Выход в море' }, metrics: { distance: 'Морские мили' },
        effects: { 'cargo.arrived': 'Груз принят' },
      },
    };
    try {
      const frames = [
        { tick: 0, frame: { scores: { north: 0, south: 0 } } },
        { tick: 4, frame: { scores: { north: 2, south: 0 }, effects: [{ kind: 'cargo', impact: 'arrived' }, { kind: 'cargo', impact: 'arrived' }] } },
        { tick: 6, frame: { scores: { north: 2, south: 3 } } },
        { tick: 9, frame: { scores: { north: 3, south: 3 } } },
      ];
      const events = [{ tick: 0, type: 'sailing' }, { tick: 5, type: 'bot_error' }];
      expect(replayMoments(events, frames, 'port_v0', 1).map(m => m.label))
        .toEqual(['Выход в море', 'Груз принят', 'Выход вперёд']);
      expect(replayMoments(events, frames, 'port_v0').filter(m => m.tone === 'leader').map(m => [m.tick, m.role]))
        .toEqual([[4, 'north'], [6, 'south'], [9, undefined]]);
      expect(readableMetrics({ distance: 0 }, 'port_v0')[0].label).toBe('Морские мили');
      expect(replayMoments(events, frames, 'another_game').some(m => /море|Груз/.test(m.label))).toBe(false);
      expect(readableMetrics({ distance: 2 }, 'another_game')).toEqual([]);
    } finally { delete gameProfiles.port_v0; }
  });
  it('keeps actionable errors visible at small widths and keeps live counts private', () => {
    const frames = Array.from({ length: 10 }, (_, tick) => ({ tick, frame: { slot_scores: { x: 2, y: tick } } }));
    const events = [{ type: 'bot_error', tick: 2 }, { type: 'bot_error', tick: 3 }];
    const moments = replayMoments(events, frames, undefined, 2);
    expect(moments[0].count).toBeUndefined();
    expect(moments).toHaveLength(2);
    expect(spacedReplayMoments(moments, 10, 64).map(m => m.tone)).toEqual(['error']);
    expect(spacedReplayMoments(moments, 1, 200)).toEqual([]);
    expect(replayMoments([], [{ frame: { scores: { a: 10 } } }, { frame: { scores: { a: 11 } } }])).toEqual([]);
  });
  it('distinguishes hits, misses and pickups using the installed package', () => {
    const frames = [{ tick: 2, frame: { effects: [{ kind: 'flight', impact: 'miss' }, { kind: 'pickup' }, { kind: 'flight', impact: 'hit' }] } }];
    expect(replayMoments([], frames, 'enchanted_forest_v1').map(m => m.label)).toEqual(['Взят подарок', 'Попадание']);
  });
});
