import { expect, it } from 'vitest';
import catalog from 'virtual:arena-turn-catalog';
import sources from 'virtual:arena-turn-sources';
import { findings, inspect } from './analysis';
import type { Turn } from './runChecks';
import type { CheckUI } from 'virtual:arena-turn-catalog';

it('keeps existing editors optional and isolates diagnostics by game', () => {
  const frame: Turn = {
    title: 'Порт', prompt: 'Сигнал', start: [0, 0], before: [['!']], state: { actions: [] },
    input: { snow: 0 }, command: 'push', available: false, note: 'Нет сигнала.',
  };
  const ui = { grid: 'board', shape: [1, 1] as [number, number], names: { '!': 'Маяк' } };
  expect(inspect(frame, [0, 0], true, ui)).toEqual({ title: 'Маяк', lines: ['board[0][0] == "!"'] });
  expect(findings([frame], ui)).toEqual([{ at: 0, text: 'push · Нет сигнала.' }]);
  expect(findings([frame], catalog.clients.sleigh_chase_v1)[0].text).toContain('единица снега');
  expect(Object.keys(catalog.clients).sort()).toEqual(Object.keys(sources).sort());
  expect(catalog.clients.enchanted_forest_v1.shape).toEqual([33, 33]);
  expect(catalog.clients.sleigh_chase_v1.shape).toEqual([21, 17]);
  expect(sources.enchanted_forest_v1.checks).toContain('def check_turn(');
});

it('uses the game vocabulary for steps, cell inspection and waiting', () => {
  const ui: CheckUI = {
    grid: 'chart', shape: [2, 1], stateName: 'radar', waitCommand: 'dock', steps: 'paths',
    vectors: { east: [1, 0] }, obstacles: { '!': 'маяк.' },
  };
  const frame: Turn = {
    title: 'Порт', prompt: 'Сигнал', start: [0, 0], before: [['_'], ['!']],
    state: { paths: { east: [1, 0] } }, command: 'east', available: false,
  };
  expect(inspect(frame, [1, 0], true, ui).lines).toContain('radar["paths"]["east"] = (1, 0)');
  expect(findings([frame], ui)).toEqual([{ at: 0, text: 'east · В (1, 0) маяк.' }]);
  const waiting = { ...frame, command: 'dock', available: true };
  expect(findings([waiting, waiting, waiting], ui)[0].text).toContain('dock');
});
