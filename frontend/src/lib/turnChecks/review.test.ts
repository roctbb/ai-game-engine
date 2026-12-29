import catalog from 'virtual:arena-turn-catalog';
import { describe, expect, it } from 'vitest';
import { findings, inspect } from './analysis';
import { chatCheck, checkContext } from './checkContext';
import { change, previous, record } from './history';
import { initial, marker, paint } from './layout';
import { reviewContext, tutorCheck } from './tutorCheck';
import type { Turn } from './runChecks';

const forest = catalog.clients.enchanted_forest_v1;
const river = catalog.clients.sleigh_chase_v1;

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
    expect(findings([wait, turn, turn], forest)).toEqual([{ at: 1, text: '2 × right · В (1, 0) дерево #.' }]);
    expect(findings([turn, wait, wait, wait], forest)[0].at).toBe(1);
    expect(findings([wait, wait, { ...wait, automatic: true }], forest)).toEqual([]);
  });
  it('различает героя до и после шага и показывает скрытые фигуры', () => {
    const move = {
      ...turn,
      input: { players: { '(0, 0)': { snow: 2 } } },
      after: [['.'], ['D']],
      post: { players: { '(1, 0)': { snow: 1 } } },
    };
    expect(inspect(move, [0, 0], true, forest).lines).toContain('snow = 2');
    expect(inspect(move, [1, 0], false, forest).lines).toContain('snow = 1');
    expect(
      inspect({ ...turn, before: [['B']], input: { covered: { E: [0, 0] } } }, [0, 0], true, river).lines
    ).toContain('state["covered"]["E"] = (0, 0)');
  });
  it('выбирает конкретную ошибку, не копирует вывод в сводку', () => {
    const error: Turn = { ...turn, error: { kind: 'runtime', message: 'IndexError', line: 4 }, title: 'Сбой' };
    const review = reviewContext([turn], [[turn, error]], (ts) => findings(ts, forest));
    expect(review.turn).toBe(error);
    expect(review).not.toHaveProperty('prompt');
    const { question } = tutorCheck(error, review.scenarios);
    expect(question).toContain('Сбой');
    expect(question).not.toMatch(/Преграда|личное|IndexError/);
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
  it('сначала показывает недоступную команду и не приписывает ей чужую подсказку', () => {
    const wait = { ...turn, command: 'stay', available: true, title: 'Ожидание' };
    const review = reviewContext([turn], [[wait]], () => [{ at: 0, text: 'Другой кадр' }]);
    expect(review.turn).toBe(turn);
    expect(tutorCheck(review.turn!).question).not.toContain('Другой кадр');
  });
  it('для автоматического продолжения находит кадр с вызовом бота', () => {
    const start = { ...turn, available: true, command: 'load' };
    const later = { ...start, automatic: true, stop: 'Конец', command: 'stay' };
    const review = reviewContext([], [[start, later]], () => [{ at: 1, text: 'Позже' }]);
    expect(review.turn).toBe(start);
    expect(reviewContext([], [[later]], () => []).turn).toBeUndefined();
  });
  it('передаёт в разбор только прошлый итог того же сценария', () => {
    const old = record([{ ...turn, note: 'закрытая карта' }]);
    const now = [{ ...turn, won: true }];
    const prior = [
      { at: 2, records: [{ ...old, title: 'Другой сценарий' }] },
      { at: 1, records: [old] },
    ];
    const { scenarios } = reviewContext([], [now], () => [], prior);
    expect(scenarios).toEqual([{ title: turn.title, passed: true, previous: false }]);
    expect(tutorCheck(turn, scenarios).check.scenarios).toEqual(scenarios);
    expect(tutorCheck(turn).check).not.toHaveProperty('scenarios');
    expect(JSON.stringify(scenarios)).not.toMatch(/закрытая карта|личное|Другой сценарий/);
    expect(reviewContext([], [now], () => []).scenarios[0].previous).toBeUndefined();
  });
  it('считает все сценарии независимо от длины текста и одиночных ходов', () => {
    const groups = Array.from({ length: 32 }, (_, i) => [
      { ...turn, title: 'Проверка длинного маршрута ' + i, won: i % 2 === 0 },
    ]);
    const review = reviewContext([turn], groups, () => []);
    expect(tutorCheck(turn, review.scenarios).question).not.toContain(groups[31][0].title);
    expect(reviewContext([], [...groups, ...groups, ...groups], () => []).scenarios).toHaveLength(64);
    expect(review.scenarios).toHaveLength(32);
    expect(review.scenarios.filter((s) => s.passed)).toHaveLength(16);
    expect(JSON.stringify(review.scenarios)).not.toMatch(/личное|Преграда|before/);
  });
});

describe('Контекст правого чата', () => {
  const scenario = { title: 'Проба', passed: false, previous: true };
  const frame: Turn = { ...turn, input: { hidden: true }, post: { hidden: true } };
  const context = checkContext('example', frame, [frame], { scenarios: [scenario], complete: true });

  it('краткий контекст не добавляет вывод программы или длинную сводку в вопрос', () => {
    const data = chatCheck(context, 'context');
    expect(data).toMatchObject({ action: 'context', turn_number: 1, scenarios: [scenario] });
    expect(JSON.stringify(data)).not.toMatch(/личное|hidden|logs/);
    expect(context.question).not.toMatch(/Проба|личное|hidden/);
  });
  it('по кнопке передаёт выбранный ход, для правки сохраняет проверку на копии', () => {
    const data = chatCheck(context, 'ask');
    expect(data).toMatchObject({ logs: ['личное'], scenarios: [scenario] });
    expect(data).not.toHaveProperty('action');
    expect(context.question).toContain('«Преграда», ход 1');
    expect(context.fixQuestion).toContain('правку');
    expect(chatCheck(context, 'fix').action).toBe('fix');
    expect(chatCheck(context, 'fix').scenarios).toBeUndefined();
    expect(context.trial?.baseline).toHaveLength(1);
    expect(JSON.stringify(context)).not.toContain('hidden');
  });
});

describe('Своя карта', () => {
  it('сохраняет обязательные объекты и различает берега у поворота', () => {
    const map = initial(river.editor);
    expect(paint(map, river.editor!, 'actor:1', [0, 1])).toBeTruthy();
    expect(paint(map, river.editor!, 'trees', [2, 9])).toBeTruthy();
    expect(paint(map, river.editor!, 'blocks', [4, 8])).toBe('');
    expect(paint(map, river.editor!, 'blocks', [14, 8])).toBe('');
    expect(marker(map, river.editor!, [4, 8])).toBe('w');
    expect(marker(map, river.editor!, [14, 8])).toBe('W');
    expect(paint(map, river.editor!, 'actor:0', [14, 8])).toBeTruthy();
  });
  it('не разрешает застроить домик, героя и поляну', () => {
    const map = initial(forest.editor);
    for (const pos of [
      [2, 2],
      [5, 3],
      [15, 15],
    ] as [number, number][])
      expect(paint(map, forest.editor!, 'blocks', pos)).toBeTruthy();
    expect(paint(map, forest.editor!, 'blocks', [9, 3])).toBe('');
    expect(map.giftsAt).toEqual([]);
    expect(paint(map, forest.editor!, 'erase', [9, 3])).toBe('');
    expect(marker(map, forest.editor!, [9, 3])).toBe('.');
  });
});
