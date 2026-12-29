import { ref } from 'vue';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { useSlotDraft } from './useSlotDraft';
import type { SlotStateDto } from './api';

function storage() {
  const values = new Map<string, string>();
  return {
    setItem(key: string, value: string) { values.set(key, value); },
    removeItem(key: string) { values.delete(key); },
    getItem(key: string) { return values.get(key) ?? null; },
  };
}

function slot(code: string, revision: number): SlotStateDto {
  return { code, revision, state: 'filled', required: true, slot_key: 'watch' };
}

function editor() {
  const code = ref(''), saved = ref('');
  return { ...useSlotDraft(code, saved), code, saved };
}

beforeEach(() => {
  vi.stubGlobal('localStorage', storage());
  vi.stubGlobal('sessionStorage', storage());
});
afterEach(() => { vi.unstubAllGlobals(); });

it('keeps edits made during an autosave and ignores late replies for other programs', () => {
  const e = editor();
  e.open('first', slot('original', 3));
  e.code.value = 'more typing';
  e.savedRevision('first', 'sent earlier', 4);
  expect(e.saved.value).toBe('sent earlier');
  expect(e.code.value).toBe('more typing');
  const reopened = editor();
  reopened.open('first', slot('sent earlier', 4));
  expect(reopened.code.value).toBe('more typing');
  expect(reopened.conflict.value).toBeUndefined();
  e.open('second', slot('other program', 1));
  e.savedRevision('first', 'late reply', 5);
  expect(e.revision()).toBe(1);
  expect(e.saved.value).toBe('other program');
});

it('preserves both versions across reloads until the author chooses how to resolve the conflict', () => {
  const e = editor();
  e.open('task', slot('start', 1));
  e.code.value = 'mine';
  e.persist();
  const next = slot('another tab', 2);
  e.check(next);
  expect(e.comparing.value).toBe(true);
  expect(e.conflict.value?.code).toBe('another tab');
  const reopened = editor();
  reopened.open('task', next);
  expect(reopened.code.value).toBe('mine');
  expect(reopened.conflict.value?.code).toBe('another tab');
  reopened.useLocal();
  expect(reopened.revision()).toBe(2);
  expect(reopened.saved.value).toBe('another tab');
  expect(reopened.code.value).toBe('mine');
  reopened.check(slot('latest', 3));
  reopened.useRemote();
  expect(reopened.code.value).toBe('latest');
  expect(localStorage.getItem('task')).toBeNull();
});

it('does not erase a newer durable copy from another tab after saving', () => {
  const a = editor();
  a.open('task', slot('base', 1));
  a.code.value = 'a';
  a.persist();
  vi.stubGlobal('sessionStorage', storage());
  const b = editor();
  b.open('task', slot('base', 1));
  b.code.value = 'b';
  b.persist();
  a.savedRevision('task', 'a', 2);
  vi.stubGlobal('sessionStorage', storage());
  const other = editor();
  other.open('task', slot('a', 2));
  expect(other.code.value).toBe('b');
  expect(other.conflict.value?.code).toBe('a');
});

it('asks before overwriting an unversioned draft from an earlier client', () => {
  localStorage.setItem('legacy', 'local source');
  const e = editor();
  e.open('legacy', slot('on server', 3));
  expect(e.conflict.value?.code).toBe('on server');
  expect(e.code.value).toBe('local source');
  e.useLocal();
  e.savedRevision('legacy', 'local source', 4);
  expect(localStorage.getItem('legacy')).toBeNull();
});
