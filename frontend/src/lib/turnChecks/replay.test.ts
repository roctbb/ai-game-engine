import { describe, expect, it } from 'vitest';
import { casePosition, diagnose, route } from './replay';
import type { Point, Turn } from './runChecks';

function walk(sequence: number[][]): Turn[] {
  return sequence.slice(1).map((end, i) => ({
    title: '', prompt: '', start: sequence[i] as Point, end: end as Point, before: [],
    state: { actions: [] }, command: end[0] > sequence[i][0] ? 'right' : 'left',
  }));
}

describe('Маршрут и повтор ходов', () => {
  const turns = walk([[1, 1], [2, 1], [1, 1], [2, 1], [1, 1], [2, 1], [1, 1]]);
  it('сохраняет номера отдельных ситуаций и серий при проверке одной и всех', () => {
    const single = turns.map((turn, i) => ({ ...turn, single: i }));
    const multi = turns.map((turn, index) => ({ ...turn, scenario: { index, step: 1, limit: 5 } }));
    expect(casePosition([multi[3]], 3)).toBe(0);
    expect(casePosition(multi, 3)).toBe(3);
    expect(casePosition([single[4]], 4)).toBe(0);
    expect(casePosition(single, 4)).toBe(4);
    expect(casePosition(multi.slice(0, 3), 5)).toBe(0);
    expect(casePosition([], 1)).toBe(0);
  });

  it('показывает полный цикл после двух кругов и находит его начало', () => {
    expect(diagnose(turns.slice(0, 3)).loop).toBeUndefined();
    expect(diagnose(turns).loop).toEqual({ first: 0, last: 5, period: 2, laps: 3 });
    const extra = walk([[1, 0], [1, 1]]);
    expect(diagnose([...extra, ...turns]).loop?.first).toBe(1);
    const square = [[0, 0], [0, 1], [1, 1], [1, 0]];
    expect(diagnose(walk([...square, ...square, [0, 0]])).loop?.period).toBe(4);
  });
  it('не считает подбор, прикрытие, лепку или копание частью цикла', () => {
    for (const change of [{ points: 1 }, { progress: true }, { automatic: true }, { command: 'dig_down' }]) {
      const moves = turns.map((t, i) => i === 2 ? { ...t, ...change } : t);
      expect(diagnose(moves).loop).toBeUndefined();
    }
  });
  it('считает неудачные шаги отдельно от ожидания и не рисует лишних точек', () => {
    const moves = walk([[0, 0], [1, 0], [1, 0], [1, 0], [1, 0], [2, 0]]);
    moves[1].command = 'stay';
    moves[2].command = 'load';
    expect(diagnose(moves)).toEqual({ blocked: 1, loop: undefined });
    expect(route(moves)).toEqual([[0, 0], [1, 0], [2, 0]]);
    expect(route([])).toEqual([]);
  });
});
