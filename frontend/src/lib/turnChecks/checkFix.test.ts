import games from 'virtual:arena-turn-catalog';
import { describe, expect, it } from 'vitest';
import { editLabel } from '../tutor';
import { prepareTrial, previewCode, testFix } from './checkFix';
import { initial } from './layout';
import { tutorCheck } from './tutorCheck';
import type { Turn, runChecks } from './runChecks';

const draft = 'def f(x):\r\n    return y\r\n';
const reply = { answer: 'Исправь имя.', example: '    return x', edit: { start: 2, end: 2 } };
const turn: Turn = {
  title: 'Проба', single: 0, prompt: 'Сделай ход', start: [0, 0], before: [['@']], state: {},
  error: { kind: 'runtime', message: 'NameError', line: 2 },
};
const move: Turn = { ...turn, command: 'left', error: undefined, available: true };
const scenario: Turn = { ...turn, single: undefined, scenario: { index: 3, step: 2, limit: 6 } };

describe('Проверка правки на копии черновика', () => {
  it('передаёт выбор участника отдельно от сообщения об ошибке', () => {
    for (const action of ['fix', 'explain'] as const) {
      const result = tutorCheck(turn, undefined, action);
      expect(result.check.action).toBe(action);
      expect(result.check).toHaveProperty('error', turn.error);
      expect(result.question).toContain(action === 'fix' ? 'правку' : 'без нового кода');
      expect(result.question).not.toContain('NameError');
    }
    expect(tutorCheck(turn).check).not.toHaveProperty('action');
  });
  it('заменяет целые строки и сохраняет финальный перенос и отступы', () => {
    expect(previewCode(draft, reply)).toBe('def f(x):\n    return x\n');
    expect(previewCode(draft, { ...reply, edit: { start: 2, end: 1 }, example: '    y = x' }))
      .toBe('def f(x):\n    y = x\n    return y\n');
    expect(previewCode('a\nb\nc', { ...reply, edit: { start: 2, end: 3 }, example: 'd' })).toBe('a\nd');
    expect(editLabel(reply.edit)).toBe('Замена строки 2');
    expect(editLabel({ start: 1, end: 0 })).toBe('Вставка перед строкой 1');
    expect(editLabel({ start: 2, end: 4 })).toBe('Замена строк 2–4');
  });
  it('не применяет пример без места в коде и ошибочные диапазоны', () => {
    for (const edit of [null, undefined, { start: 0, end: 1 }, { start: 2, end: 4 },
      { start: 3, end: 1 }, { start: 1.5, end: 2 }]) {
      expect(previewCode(draft, { ...reply, edit })).toBeNull();
    }
    expect(previewCode(draft, { ...reply, example: '    return y' })).toBeNull();
    expect(previewCode(draft, { ...reply, example: 'a\n'.repeat(20) + 'b' })).toBeNull();
    expect(prepareTrial({ ...turn, automatic: true }, [])).toBeUndefined();
  });
  it('передаёт в браузер только выбранную проверку и показывает результат хода без утверждения о победе', async () => {
    const trial = prepareTrial(turn, [])!;
    expect(trial.before).toContain('строке 2');
    const run: typeof runChecks = async (game, code, role, signal, receive, _, __, plan) => {
      expect([game, role, plan]).toEqual(['harbor', 'pilot', { single: 0 }]);
      expect(code).toBe('def f(x):\n    return x\n');
      receive(move);
    };
    const after = await testFix(run, 'harbor', 'pilot', draft, reply, trial, new AbortController().signal);
    expect(after).toEqual({ selected: 'Команда «left».' });
    expect(draft).toContain('return y');
  });
  it('сравнивает итог одного и того же сценария, даже если изменилось число ходов', async () => {
    const trial = prepareTrial(scenario, [scenario])!;
    expect(trial.before).toContain('Ход 2');
    const run: typeof runChecks = async (_, __, ___, signal, receive, progress, catalog, plan) => {
      expect(plan).toEqual({ scenario: 3 });
      receive({ ...move, single: undefined, scenario: { index: 3, step: 1, limit: 6 }, won: true });
    };
    const after = await testFix(run, 'harbor', 'pilot', draft, reply, trial, new AbortController().signal);
    expect(after.selected).toContain('Ход 1');
    expect(after.selected).toContain('Цель достигнута');
  });
  it('показывает новые и потерянные цели при неизменном общем счёте', async () => {
    const b = { ...scenario, title: 'Второй', scenario: { index: 4, step: 1, limit: 6 }, won: true, error: undefined };
    const ends = [scenario, b];
    const trial = prepareTrial(scenario, ends, undefined, true)!;
    b.won = false; // The selection can change while the assistant is answering.
    const run: typeof runChecks = async (_, __, ___, signal, receive, progress, catalog, plan) => {
      expect(plan).toBeUndefined();
      receive(move);
      receive({ ...scenario, error: undefined, command: 'left', won: false });
      receive({ ...scenario, error: undefined, command: 'right', won: true });
      receive(b);
    };
    const after = await testFix(run, 'harbor', 'pilot', draft, reply, trial, new AbortController().signal);
    expect(after.selected).toContain('«right»');
    expect(after.comparison).toEqual({ total: 2, before: 1, after: 1, gained: ['Проба'], lost: ['Второй'] });
  });
  it('не считает прерванные, недостающие или другие сценарии проигранными', async () => {
    const trial = prepareTrial(turn, [scenario], undefined, true)!;
    for (const partial of [[], [{ ...scenario, timedOut: true }], [{ ...scenario, title: 'Другой' }]]) {
      const run: typeof runChecks = async (_, __, ___, signal, receive) => {
        receive(move);
        partial.forEach(receive);
      };
      const after = await testFix(run, 'harbor', 'pilot', draft, reply, trial, new AbortController().signal);
      expect(after).toEqual({ selected: 'Команда «left».' });
    }
    expect(prepareTrial(turn, [{ ...scenario, timedOut: true }], undefined, true)?.baseline).toBeUndefined();
  });
  it('не теряет пользовательскую карту и не выдаёт остановленный запуск за результат', async () => {
    const layout = initial(games.clients.enchanted_forest_v1.editor);
    const custom = { ...scenario, scenario: { ...scenario.scenario!, index: -1 } };
    expect(prepareTrial(custom, [custom])).toBeUndefined();
    const trial = prepareTrial(custom, [custom], layout)!;
    const saved = layout.limit;
    layout.limit = Number(layout.limit) + 1;
    const task = new AbortController();
    const run: typeof runChecks = async (_, __, ___, signal, receive, progress, catalog, plan) => {
      expect(plan).toMatchObject({ scenario: -1, layout: { limit: saved } });
      receive(custom);
      task.abort();
    };
    await expect(testFix(run, 'forest', 'elf', draft, reply, trial, task.signal)).rejects.toThrow();
    await expect(testFix(async () => {}, 'forest', 'elf', draft, reply, trial, new AbortController().signal))
      .rejects.toThrow('не вернул результат');
  });
});
