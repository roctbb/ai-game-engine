import { describe, expect, it } from 'vitest';
import type { Turn } from './runChecks';
import { tutorCheck } from './tutorCheck';

const before = Array.from({ length: 21 }, () => Array<string>(17).fill('.'));
before[13][15] = 'B';
const input: Turn = {
  title: 'Занятая база', prompt: 'Ячейка занята.', start: [13, 14], before,
  state: { actions: ['stay', 'left', 'right'] }, logs: ['0', '1', '2', '3', '4'],
};

describe('Спросить Нейрослава о проверке хода', () => {
  it('передаёт карту по столбцам и сохраняет недоступную команду и нулевой счёт', () => {
    const result = tutorCheck({
      ...input, command: 'down', available: false, end: [13, 14], target: [13, 14],
      points: 0, after: before, note: 'Герой остался на месте.',
    });
    expect(result.question).toContain('Занятая база');
    expect(result.check.before[13][15]).toBe('B');
    expect(result.check).toMatchObject({
      move: { command: 'down', available: false, points: 0, after: result.check.before },
      logs: ['1', '2', '3', '4'],
    });
    expect(result.check).not.toHaveProperty('error');
  });

  it('оставляет сообщение об ошибке в данных проверки', () => {
    const error = { kind: 'runtime', line: 4, message: 'IndexError' } as const;
    const result = tutorCheck({ ...input, error });
    expect(result.question).toContain('строке 4');
    expect(result.question).not.toContain('IndexError');
    expect(result.check).toMatchObject({ error });
    expect(result.check).not.toHaveProperty('move');
  });
});
