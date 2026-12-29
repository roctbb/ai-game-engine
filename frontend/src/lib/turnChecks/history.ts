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

// Compare only the public replay. Never store draft source, debug input or logs.
export function firstDifference(left: Recording, right: Recording) {
  const count = Math.max(left.frames.length, right.frames.length);
  for (let index = 0; index < count; index++) {
    const a = left.frames[index], b = right.frames[index];
    if (!a || !b) return { index, text: 'Одна попытка уже завершилась' };
    if (a.start.join() !== b.start.join()) return { index, text: 'Разные начальные позиции' };
    if (a.command !== b.command) return { index, text: a.command + ' → ' + b.command };
    if (a.end.join() !== b.end.join()) return { index, text: 'Разные позиции после хода' };
    if (a.board.length !== b.board.length || a.board.some((col, x) => col !== b.board[x]))
      return { index, text: 'Изменилось поле' };
    if (a.note !== b.note) return { index, text: 'Разные результаты хода' };
  }
  if (count && (left.status !== right.status || left.won !== right.won))
    return { index: count - 1, text: left.status + ' → ' + right.status };
  return undefined;
}

const plurals = new Intl.PluralRules('ru');
export function moves(n: number) {
  const form = plurals.select(n);
  return n + ' ' + (form === 'one' ? 'ход' : form === 'few' ? 'хода' : 'ходов');
}

export function moveBudget(used: number, limit: number) {
  return used + ' из ' + limit + (plurals.select(limit) === 'one' ? ' хода' : ' ходов');
}

export function pathSummary(path: Turn[]) {
  const last = path.at(-1), shortest = last?.scenario?.shortest;
  if (shortest == null || !last) return '';
  const delta = path.length - shortest;
  if (!last.won || delta < 0) return 'минимум ' + moves(shortest);
  return delta === 0 ? 'оптимально' : '+' + moves(delta) + ' к минимуму ' + shortest;
}
