import type { Point, Turn } from './runChecks';

export type SavedFrame = { board: string[]; start: Point; end: Point; command: string; note: string };
export type Recording = { title: string; won: boolean; status: string; steps: number; frames: SavedFrame[] };
export type Attempt = { at: number; records: Recording[] };

export function record(turns: Turn[]): Recording {
  const end = turns[turns.length - 1];
  return {
    title: end.title,
    won: !!end.won,
    steps: turns.length - Number(!!end.error),
    status: end.error ? 'Ошибка' : end.won ? 'Пройдено' : 'Не пройдено',
    frames: turns.map((t) => ({
      start: t.start,
      end: t.end ?? t.start,
      command: t.error ? 'Ошибка' : t.automatic ? 'Автоматически' : t.command!,
      note: t.error ? 'Ход прерван' : (t.note ?? ''),
      board: (t.after ?? t.before).map((col) => col.join('')),
    })),
  };
}
export function change(now: Recording, old?: Recording) {
  if (!old) return 'Первая проверка';
  if (!now.won && old.won) return 'Перестал проходить';
  if (now.won && !old.won) return 'Теперь пройдено';
  if (!now.won) return now.status === old.status ? 'Без изменений' : now.status;
  const delta = now.steps - old.steps;
  return delta === 0 ? 'Без изменений' : (delta > 0 ? '+' : '−') + Math.abs(delta) + ' ход.';
}
export function previous(attempts: Attempt[], title: string) {
  return attempts.flatMap((a) => a.records).find((r) => r.title === title);
}
export function saveHistory(scope: string, attempts?: Attempt[]): Promise<Attempt[]> {
  return new Promise((resolve, reject) => {
    const req = indexedDB.open('arena-check-replays', 1);
    req.onupgradeneeded = () => req.result.createObjectStore('history');
    req.onerror = () => reject(req.error);
    req.onsuccess = () => {
      const db = req.result;
      const tx = db.transaction('history', attempts ? 'readwrite' : 'readonly');
      const table = tx.objectStore('history');
      const op = attempts
        ? attempts.length
          ? table.put(JSON.parse(JSON.stringify(attempts)), scope)
          : table.delete(scope)
        : table.get(scope);
      tx.oncomplete = () => {
        db.close();
        resolve(attempts ?? op.result ?? []);
      };
      tx.onabort = () => {
        db.close();
        reject(tx.error);
      };
    };
  });
}
