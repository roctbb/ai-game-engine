import { describe, expect, it } from 'vitest';
import { findings, inspect } from './analysis';
import { change, previous, record } from './history';
import { initial, marker, paint } from './layout';
import { reviewContext, tutorCheck } from './tutorCheck';
import type { Turn } from './runChecks';

const turn: Turn = {
  title: 'Преграда',
  prompt: 'До базы',
  start: [0, 0],
  end: [0, 0],
  before: [['D'], ['#']],
  state: { actions: ['stay'] },
  command: 'right',
  available: false,
  logs: ['личное'],
  scenario: { index: 1, step: 1, limit: 10 },
};

describe('Разбор проверки', () => {
  it('объединяет одинаковые причины и связывает их с первым ходом', () => {
    const wait = { ...turn, command: 'stay', available: true };
    expect(findings([wait, turn, turn], true)).toEqual([{ at: 1, text: '2 × right · В (1, 0) дерево #.' }]);
    expect(findings([turn, wait, wait, wait], true)[0].at).toBe(1);
    expect(findings([wait, wait, { ...wait, automatic: true }], true)).toEqual([]);
  });
  it('различает героя до и после шага и показывает скрытые фигуры', () => {
    const move = {
      ...turn,
      input: { players: { '(0, 0)': { snow: 2 } } },
      after: [['.'], ['D']],
      post: { players: { '(1, 0)': { snow: 1 } } },
    };
    expect(inspect(move, [0, 0], true, true).lines).toContain('snow = 2');
    expect(inspect(move, [1, 0], false, true).lines).toContain('snow = 1');
    expect(
      inspect({ ...turn, before: [['B']], input: { covered: { E: [0, 0] } } }, [0, 0], true, false).lines
    ).toContain('state["covered"]["E"] = (0, 0)');
  });
  it('выбирает конкретную ошибку, не копирует вывод в сводку', () => {
    const error: Turn = { ...turn, error: { kind: 'runtime', message: 'IndexError', line: 4 }, title: 'Сбой' };
    const review = reviewContext([turn], [[turn, error]], (ts) => findings(ts, true));
    expect(review.turn).toBe(error);
    expect(review.prompt).toContain('Преграда');
    expect(review.prompt).not.toContain('личное');
    expect(review.prompt.length).toBeLessThanOrEqual(1200);
    expect(tutorCheck({ ...turn, input: { secret: true }, post: { secret: true } }).check).not.toHaveProperty(
      'post'
    );
  });
  it('сравнивает последнюю попытку той же задачи без кода и логов', () => {
    const loss = record([turn]),
      win = record([{ ...turn, won: true }]);
    const old = previous(
      [
        { at: 2, records: [{ ...loss, title: 'Другое' }] },
        { at: 1, records: [win] },
      ],
      turn.title
    );
    expect(change(loss, old)).toBe('Перестал проходить');
    expect(change(win, loss)).toBe('Теперь пройдено');
    expect(change(win, { ...win, steps: 4 })).toContain('−3');
    expect(JSON.stringify(loss)).not.toContain('личное');
  });
});

describe('Своя карта', () => {
  it('сохраняет обязательные объекты и различает берега у поворота', () => {
    const map = initial(false);
    expect(paint(map, false, 'hero1', [0, 1])).toBeTruthy();
    expect(paint(map, false, 'tree', [2, 9])).toBeTruthy();
    expect(paint(map, false, 'block', [4, 8])).toBe('');
    expect(paint(map, false, 'block', [14, 8])).toBe('');
    expect(marker(map, false, [4, 8])).toBe('w');
    expect(marker(map, false, [14, 8])).toBe('W');
    expect(paint(map, false, 'hero0', [14, 8])).toBeTruthy();
  });
  it('не разрешает застроить домик, героя и поляну', () => {
    const map = initial(true);
    for (const pos of [
      [2, 2],
      [5, 3],
      [15, 15],
    ] as [number, number][])
      expect(paint(map, true, 'block', pos)).toBeTruthy();
    expect(paint(map, true, 'block', [9, 3])).toBe('');
    expect(map.giftsAt).toEqual([]);
    expect(paint(map, true, 'erase', [9, 3])).toBe('');
    expect(marker(map, true, [9, 3])).toBe('.');
  });
});
