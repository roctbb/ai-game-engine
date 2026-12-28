import { describe, expect, it } from 'vitest';
import { attemptPresentation, attemptReason, codeErrorHint } from './attemptPresentation';
import type { RunDto } from './api';

function run(result_payload: RunDto['result_payload'], status: RunDto['status'] = 'finished') {
  return { status, result_payload } as RunDto;
}

describe('attempt list and review', () => {
  it('shows the same concise reason and line as the detailed review, with zero preserved', () => {
    const message = 'IndexError: list index out of range';
    const item = run({ code_error: { message, line: 3 }, metrics: { score: 0 } });
    expect(attemptPresentation(item)).toMatchObject({ label: 'Ошибка кода', score: '0' });
    expect(attemptReason(item)).toBe(message + ' · строка 3');
    expect(codeErrorHint(message)).toBe('В списке нет элемента с таким индексом.');
    expect(codeErrorHint('NameError')).toBe('');
  });
  it('recognises reached_exit and distinguishes a missing score from zero', () => {
    expect(attemptPresentation(run({ metrics: { reached_exit: true, score: 874 } }))).toMatchObject({ label: 'Решено', score: '874' });
    expect(attemptPresentation(run(null, 'running'))).toMatchObject({ label: 'Выполняется', score: '—' });
    expect(attemptPresentation(run({ metrics: { reached_exit: false } })).tone).toBe('partial');
  });
});
