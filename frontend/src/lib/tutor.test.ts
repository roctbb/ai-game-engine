import { describe, expect, it } from 'vitest';
import { codeLines, codeParts, errorTick, frameIndex, tutorScope } from './tutor';
import { replayMoments } from './replayInsights';

describe('Tutor evidence for lobby questions', () => {
  const editor = { lobbyId: 'practice', slot: 'p1', character: 'pilot', code: 'private draft' };
  const question = 'Напиши функцию';
  it.each([true, false])('uses the same minimal preflight outside the editor (%s)', outsideEditor => {
    const scope = tutorScope('learn', { ...editor, outsideEditor });
    expect(scope.plan(question, false)).toEqual({
      intent: 'auto', hasDraft: true, preview: { slot: 'p1', character: 'pilot', question },
    });
    expect(scope.plan(question, true)).toEqual({ intent: 'chat', hasDraft: true, preview: undefined });
  });
  it('can ask for Python without a role or a draft on the lobby documentation page', () => {
    const scope = tutorScope('learn', { lobbyId: 'practice', slot: 'rules', outsideEditor: true });
    expect(scope.plan(question, false)).toEqual({ intent: 'auto', hasDraft: false, preview: undefined });
  });
  it('keeps reference-only sessions, solo tasks, debugging and replay snapshots explicit', () => {
    expect(tutorScope('reference', editor).plan(question, false))
      .toEqual({ intent: 'chat', hasDraft: false, preview: undefined });
    expect(tutorScope('debug', editor).plan(question, false))
      .toEqual({ intent: 'chat', hasDraft: true, preview: undefined });
    expect(tutorScope('learn', { ...editor, runId: 'recording' }).plan(question, false))
      .toEqual({ intent: 'chat', hasDraft: false, preview: undefined });
    expect(tutorScope('learn', { slot: 'rules', rulesOnly: true }).plan(question, false))
      .toEqual({ intent: 'rules', hasDraft: false, preview: undefined });
    expect(tutorScope('learn', { slot: 'p1' }).automatic).toBe(false);
    expect(tutorScope('off', editor).automatic).toBe(false);
  });
});

describe('Tutor replay and code navigation', () => {
  const frames = [{ tick: 0 }, { tick: 7 }, { tick: 8 }];
  it('uses the input tick for forest errors and the resulting tick in the sleigh race', () => {
    expect(errorTick('enchanted_forest_v1', 7, frames)).toBe(8);
    expect(errorTick('enchanted_forest_v1', 8, frames)).toBe(8);
    expect(errorTick('sleigh_chase_v1', 7, frames)).toBe(7);
    expect(frameIndex(frames, 7)).toBe(1);
    expect(frameIndex(frames, 5)).toBe(-1);
  });
  it('extracts the winter engine line even when a separate line field is absent', () => {
    const [moment] = replayMoments([{ type: 'bot_error', tick: 7, message: 'Строка 17 · IndexError' }], frames);
    expect(moment.line).toBe(17);
  });
  it('keeps every character when highlighting a neutral example', () => {
    const source = "cities = set()\ncities.add('Тула')\nprint('Тула' in cities)";
    const parts = codeParts(source);
    expect(parts.map(part => part.text).join('')).toBe(source);
    expect(parts.some(part => part.className === 'tok-string')).toBe(true);
  });
  it('distinguishes visual wrapping from Python line breaks and indentation', () => {
    const text = 'def f():\n    """foo\n    bar"""\n\n    return True\n';
    const lines = codeLines(text);
    expect(lines.map(line => line.parts.map(part => part.text).join('')).join('\n')).toBe(text);
    expect(lines[1].indent).toBeGreaterThan(lines[0].indent);
    expect(lines[2].parts.at(-1)?.className).toContain('tok-string');
  });
});
