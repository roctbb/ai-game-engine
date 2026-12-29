import { ref, type Ref } from 'vue';
import type { SlotStateDto } from './api';
import { readCopy, storeCopy, type Draft } from './draftRecovery';

const keyPrefix = 'arena:workspace:';
type SavedDraft = Draft & { savedAt?: string };
const normalized = (s: string) => s.trimEnd();
const remote = (slot?: SlotStateDto): Draft => ({ code: slot?.code ?? '', revision: slot?.revision ?? 0 });

/** An autosave belongs to the revision that was opened, even if a background
 * workspace refresh has returned a newer one. Keep a private tab copy and the
 * last durable copy for reopening the browser on the same device. */
export function useSlotDraft(code: Ref<string>, saved: Ref<string>) {
  const conflict = ref<Draft>();
  const comparing = ref(false);
  const failed = ref(false);
  let base = 0, key = '';
  let lastDurable: string | null = null;

  function clear() {
    if (!key) return;
    storeCopy(keyPrefix + key);
    try {
      // A newer copy from another tab must survive our successful save.
      if (lastDurable !== null && localStorage.getItem(key) === lastDurable) localStorage.removeItem(key);
      lastDurable = null;
    } catch { failed.value = true; }
  }

  function persist() {
    if (!key) return;
    if (code.value === saved.value && !conflict.value) return clear();
    const draft: Draft = { code: code.value, revision: base };
    const tabSaved = storeCopy(keyPrefix + key, draft);
    try {
      const raw = JSON.stringify({ ...draft, savedAt: new Date().toISOString() });
      localStorage.setItem(key, raw);
      lastDurable = raw;
      failed.value = !tabSaved;
    } catch { failed.value = true; }
  }

  function receive(next: Draft) {
    if (normalized(next.code) === normalized(code.value)) {
      base = next.revision;
      saved.value = code.value;
      conflict.value = undefined;
      comparing.value = false;
      clear();
    } else if (next.revision !== base || conflict.value) {
      if (conflict.value?.revision !== next.revision) comparing.value = true;
      conflict.value = next;
    }
  }

  function open(id: string, slot?: SlotStateDto, starter = '') {
    key = id;
    base = slot?.revision ?? 0;
    saved.value = slot?.code ?? '';
    conflict.value = undefined;
    comparing.value = failed.value = false;
    lastDurable = null;
    let copy: SavedDraft | undefined = id ? readCopy(keyPrefix + id) : undefined;
    try {
      const raw = id ? localStorage.getItem(id) : null;
      if (raw !== null) {
        let parsed;
        try { parsed = JSON.parse(raw); } catch { /* legacy code without a wrapper */ }
        const durable = typeof parsed?.code === 'string' ? {
          code: parsed.code, savedAt: parsed.savedAt,
          revision: Number.isInteger(parsed.revision) ? parsed.revision : parsed.base === saved.value ? base : -1,
        } : { code: raw, revision: -1 };
        if (!copy || (copy.code === durable.code && copy.revision === durable.revision)) {
          lastDurable = raw;
          copy = durable;
        }
      }
    } catch { failed.value = true; }
    code.value = copy?.code ?? slot?.code ?? starter;
    if (copy) {
      base = copy.revision;
      receive(remote(slot));
    }
    return copy?.savedAt;
  }

  function useRemote() {
    if (!conflict.value) return;
    code.value = conflict.value.code;
    receive(conflict.value);
  }

  function useLocal() {
    if (!conflict.value) return;
    base = conflict.value.revision;
    saved.value = conflict.value.code;
    conflict.value = undefined;
    comparing.value = false;
    persist();
  }

  function savedRevision(id: string, text: string, revision: number) {
    if (id !== key || revision < base) return;
    base = revision;
    conflict.value = undefined;
    comparing.value = false;
    saved.value = text;
    persist();
  }

  return {
    conflict, comparing, failed, open, persist, useRemote, useLocal, savedRevision,
    revision: () => base, check: (slot?: SlotStateDto) => receive(remote(slot)),
  };
}
