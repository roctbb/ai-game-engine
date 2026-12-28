import { describe, expect, it } from 'vitest';
import { codeLines, codeParts, errorTick, frameIndex } from './tutor';
import { replayMoments } from './replayInsights';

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
