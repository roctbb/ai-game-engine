import { afterEach, describe, expect, it, vi } from 'vitest';
import { draftDiff, readCopy, storeCopy } from './draftRecovery';

describe('tab-local draft recovery', () => {
  afterEach(() => vi.unstubAllGlobals());

  it('reads legacy copies, saves empty drafts and only clears the chosen copy', () => {
    const data = new Map([['old', 'def solve(): pass']]);
    vi.stubGlobal('sessionStorage', {
      getItem: (k: string) => data.get(k) ?? null, setItem: (k: string, value: string) => data.set(k, value),
      removeItem: (k: string) => data.delete(k),
    });
    expect(readCopy('old')).toEqual({ code: 'def solve(): pass', revision: -1 });
    expect(storeCopy('new', { code: '', revision: 3 })).toBe(true);
    expect(readCopy('new')).toEqual({ code: '', revision: 3 });
    expect(storeCopy('new')).toBe(true);
    expect(readCopy('new')).toBeUndefined();
    expect(data.has('old')).toBe(true);
    data.set('new', 'arena-draft-v2\n{"revision":7}');
    expect(readCopy('new')).toBeUndefined();
  });

  it('reports unavailable storage without blocking the server save', () => {
    vi.stubGlobal('sessionStorage', undefined);
    expect(readCopy('k')).toBeUndefined();
    expect(storeCopy('k', { code: 'pass', revision: 0 })).toBe(false);
  });

  it('preserves both sources and original line numbers including for large pasted drafts', () => {
    const lots = (value: string) => ['start', ...Array(800).fill(value), 'end'].join('\n');
    for (const [a, b] of [['', ''], ['a', ''], ['', 'b'], ['a\nb\nc\nd\n', 'a\nB\nc\nD\n'], [lots('a'), lots('b')]]) {
      const rows = draftDiff(a, b);
      for (const [side, text] of [['remote', a], ['local', b]] as const) {
        const kept = rows.filter(row => row[side]);
        expect(kept.map(row => row.text).join('\n')).toBe(text);
        expect(kept.every((row, i) => row[side] === i + 1)).toBe(true);
      }
    }
    expect(draftDiff('a\r\nb', 'a\nb')).toHaveLength(2);
  });
});
