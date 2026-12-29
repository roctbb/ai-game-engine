import { describe, expect, it } from 'vitest';
import { firstDifference, moves, moveBudget, pathSummary, record, type SavedFrame } from './history';
import type { Turn } from './runChecks';

const turn: Turn = { title: 'Порт', prompt: 'Дойти до причала', start: [1, 0], end: [2, 0],
  before: [['.', '#'], ['@', '.']], state: { private: 'скрыто' }, logs: ['печать'], command: 'east' };

describe('comparison of check recordings', () => {
  it('only stores public frames and jumps to the first changed command or result', () => {
    const a = record([turn, turn, turn]);
    expect(JSON.stringify(a)).not.toMatch(/скрыто|печать/);
    expect(firstDifference(a, a)).toBeUndefined();
    const changes: Partial<SavedFrame>[] = [
      { start: [0, 0] }, { end: [2, 1] }, { board: ['.', 'o'] }, { note: 'Доставка' }, { command: 'turn' },
    ];
    for (const change of changes) {
      const b = structuredClone(a);
      Object.assign(b.frames[1], change);
      b.frames[2].command = 'north';
      expect(firstDifference(a, b)?.index).toBe(1);
    }
    expect(firstDifference(a, record([turn, turn]))?.index).toBe(2);
  });
  it('declines move counts including irregular limits and only marks a successful shortest route optimal', () => {
    expect([1, 2, 5, 11, 12, 21].map(moves)).toEqual(['1 ход', '2 хода', '5 ходов', '11 ходов', '12 ходов', '21 ход']);
    expect(moveBudget(1, 2)).toBe('1 из 2 ходов');
    expect(moveBudget(1, 21)).toBe('1 из 21 хода');
    expect(pathSummary([])).toBe('');
    const end = { ...turn, scenario: { index: 0, step: 2, limit: 6, shortest: 2 }, won: true };
    expect(pathSummary([turn, end])).toBe('оптимально');
    expect(pathSummary([turn, turn, end])).toBe('+1 ход к минимуму 2');
    expect(pathSummary([turn, { ...end, won: false }])).toBe('минимум 2 хода');
  });
});
