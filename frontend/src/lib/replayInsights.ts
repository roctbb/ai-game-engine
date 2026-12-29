import { gameProfile, type GameProfile } from './gameProfile';

export type ReplayRecord = Record<string, unknown>;
export interface ReplayMoment { id: string; tick: number; frame: number; label: string; detail: string; tone: 'event' | 'error' | 'leader'; line?: number; role?: string; count?: number; endTick?: number }
export const record = (value: unknown): ReplayRecord => value && typeof value === 'object' && !Array.isArray(value) ? value as ReplayRecord : {};
const commonEvents: Record<string, string> = {
  blocked_move: 'Путь заблокирован', invalid_action: 'Недопустимая команда', invalid_move: 'Недопустимый ход',
  bot_timeout: 'Превышен лимит времени', bot_crash: 'Ошибка Python', bot_error: 'Ошибка Python',
  compile_error: 'Ошибка Python', runtime_error: 'Ошибка Python', turn_skipped: 'Ход пропущен',
  death: 'Игрок выбыл', eliminated: 'Игрок выбыл', collision: 'Столкновение', goal: 'Цель достигнута',
  win: 'Победа', winner: 'Победа', finish: 'Завершение', debug_limit: 'Отладочная запись ограничена',
};
const lookup = (labels: Record<string, string> | undefined, key: string) =>
  labels && Object.hasOwn(labels, key) ? labels[key] : undefined;

function frameMoments(frames: ReplayRecord[], config: GameProfile['replay']): ReplayMoment[] {
  const result: ReplayMoment[] = [];
  let previous: string | null | undefined;
  frames.forEach((entry, frame) => {
    const state = record(entry.frame ?? entry);
    const tick = Number(entry.tick ?? frame);
    const seen = new Set<string>();
    if (config?.effects && Array.isArray(state.effects)) {
      for (const raw of state.effects) {
        const effect = record(raw);
        const kind = String(effect.kind ?? '');
        const label = lookup(config.effects, kind + '.' + effect.impact) ?? lookup(config.effects, kind);
        if (!label || seen.has(label)) continue;
        seen.add(label);
        result.push({
          id: 'fx-' + frame + '-' + seen.size, frame, tick, label, detail: '',
          tone: config.problems?.includes(kind) ? 'error' : 'event',
          role: typeof effect.team_id === 'string' ? effect.team_id : undefined,
        });
      }
    }
    if (config?.trackLeader === false) return;
    const scores = Object.entries(record(state.scores ?? state.slot_scores));
    if (scores.length < 2 || !scores.every(([, score]) => Number.isFinite(score))) return;
    const best = scores.reduce((max, [, score]) => Math.max(max, Number(score)), -Infinity);
    const top = scores.filter(([, score]) => score === best);
    const leader = top.length === 1 ? top[0][0] : null;
    if (previous !== undefined && leader !== previous) {
      result.push({
        id: 'lead-' + frame, frame, tick, tone: 'leader', detail: '', role: leader ?? undefined,
        label: leader === null ? 'Равенство на первом месте' : previous === null ? 'Выход вперёд' : 'Смена лидера',
      });
    }
    previous = leader;
  });
  return result;
}

export function frameForTick(frames: ReplayRecord[], tick: number): number {
  // Find the first frame at or after this tick, including sparse timelines.
  let lo = 0, hi = frames.length;
  while (lo < hi) {
    const mid = Math.floor((lo + hi) / 2);
    if (Number(frames[mid].tick ?? mid) < tick) lo = mid + 1;
    else hi = mid;
  }
  return Math.min(lo, Math.max(0, frames.length - 1));
}
export function replayMoments(events: ReplayRecord[], frames: ReplayRecord[], slug?: string, throughFrame?: number): ReplayMoment[] {
  // Compute groups and changes of leader on the visible prefix only. Future ticks
  // must not leak via a group count or a sparse end frame during a live show.
  if (throughFrame !== undefined) frames = frames.slice(0, Math.max(0, throughFrame + 1));
  const lastTick = throughFrame === undefined ? Infinity : Number(frames.at(-1)?.tick ?? frames.length - 1);
  const config = gameProfile(slug).replay;
  let previousTick = 0;
  const moments = events.flatMap<ReplayMoment>((event, i) => {
    const type = String(event.type ?? event.kind ?? '');
    if (['bot_print', 'print', 'stdout', 'debug_snapshot', 'log'].includes(type)) return [];
    const explicitTick = event.tick ?? event.turn;
    const tick = explicitTick !== undefined && Number.isFinite(Number(explicitTick))
      ? Number(explicitTick) : type === 'compile_error' ? 0 : previousTick;
    previousTick = Math.max(previousTick, tick);
    const message = typeof event.message === 'string' ? event.message : '';
    if (tick > lastTick) return [];
    const label = lookup(config?.events, type) ?? lookup(commonEvents, type)
      ?? (typeof event.label === 'string' ? event.label : message ? 'Событие игры' : '');
    if (!label) return [];
    const actor = event.role ?? event.slot ?? event.actor ?? event.team_id;
    const action = typeof event.action === 'string' ? event.action : '';
    const coords = typeof event.x === 'number' && typeof event.y === 'number' ? `Клетка (${event.x}, ${event.y})` : '';
    return [{ id: String(i), tick, frame: frameForTick(frames, tick), label,
      detail: [action && `Команда: ${action}`, message, coords].filter(Boolean).join(' · '),
      tone: config?.problems?.includes(type) || /error|invalid|blocked|locked|death|crash|collision|eliminat|timeout/.test(type) ? 'error' : 'event',
      line: typeof event.line === 'number' && event.line > 0 ? event.line : Number(message.match(/^(?:Строка|line) (\d+)\b/i)?.[1]) || undefined,
      role: typeof actor === 'string' || typeof actor === 'number' ? String(actor) : undefined }];
  });
  const marked = new Set(moments.map(m => m.tick + ':' + m.label));
  for (const moment of frameMoments(frames, config)) {
    if (!marked.has(moment.tick + ':' + moment.label)) moments.push(moment);
  }
  moments.sort((a, b) => a.tick - b.tick);
  const grouped: ReplayMoment[] = [];
  const lastByKind = new Map<string, ReplayMoment>();
  for (const moment of moments) {
    const key = `${moment.label}:${moment.detail}:${moment.role ?? ''}:${moment.line ?? ''}`;
    const previous = lastByKind.get(key);
    if (moment.tone !== 'leader' && previous && moment.tick === (previous.endTick ?? previous.tick) + 1 && !moment.line) {
      previous.count = (previous.count ?? 1) + 1;
      previous.endTick = moment.tick;
    } else {
      grouped.push(moment);
      lastByKind.set(key, moment);
    }
  }
  return grouped.map(moment => moment.count ? { ...moment, label: `${moment.label} · ${moment.count} раз`, detail: `${moment.detail} · Ходы ${moment.tick}–${moment.endTick}` } : moment);
}
/** Keep the full timeline represented, giving problem markers priority. */
export function thinReplayMoments(moments: ReplayMoment[], limit = 150): ReplayMoment[] {
  if (moments.length <= limit) return moments;
  if (limit <= 0) return [];
  const selected = new Set<ReplayMoment>([moments[0]]);
  if (limit > 1) selected.add(moments[moments.length - 1]);
  const sample = (items: ReplayMoment[], count: number) => {
    for (let i = 0; i < count && items.length; i += 1) {
      selected.add(items[Math.round(i * (items.length - 1) / Math.max(1, count - 1))]);
    }
  };
  const errors = moments.filter(m => m.tone === 'error' && !selected.has(m));
  sample(errors, Math.min(errors.length, limit - selected.size));
  const leaders = moments.filter(m => m.tone === 'leader' && !selected.has(m));
  sample(leaders, Math.min(leaders.length, limit - selected.size));
  const others = moments.filter(m => !selected.has(m));
  sample(others, limit - selected.size);
  return moments.filter(m => selected.has(m));
}
// A marker always points at a real frame. Dense stretches keep errors, then
// changes of leader, and the complete list remains in the events panel.
export function spacedReplayMoments(moments: ReplayMoment[], frameCount: number, width: number): ReplayMoment[] {
  if (frameCount < 2 || width <= 0) return [];
  const priority = { error: 0, leader: 1, event: 2 };
  const candidates = thinReplayMoments(moments, Math.max(256, Math.ceil(width)));
  const ordered = [...candidates].sort((a, b) => priority[a.tone] - priority[b.tone] || a.frame - b.frame);
  const minDistance = 16 * (frameCount - 1) / width;
  const kept: ReplayMoment[] = [];
  for (const m of ordered) {
    if (kept.every(other => Math.abs(m.frame - other.frame) >= minDistance)) kept.push(m);
  }
  return kept.sort((a, b) => a.frame - b.frame);
}

const commonMetrics: Record<string, string> = {
  turns: 'Ходов', score: 'Счёт', tick: 'Ход', invalid_moves: 'Недопустимых ходов', bot_errors: 'Разных ошибок Python',
};
export function readableMetrics(value: unknown, slug?: string): { key: string; label: string; value: string }[] {
  const metrics = gameProfile(slug).replay?.metrics;
  return Object.entries(record(value)).flatMap(([key, raw]) => {
    const label = lookup(metrics, key) ?? lookup(commonMetrics, key);
    return label && typeof raw === 'number'
      ? [{ key, label, value: raw.toLocaleString('ru-RU', { maximumFractionDigits: 1 }) }] : [];
  });
}
export function boundedPreview(value: unknown): unknown {
  const visit = (v: unknown, depth: number): unknown => {
    if (depth > 2) return '…';
    if (Array.isArray(v)) return [...v.slice(0, 8).map(x => visit(x, depth + 1)), ...(v.length > 8 ? ['…'] : [])];
    if (v && typeof v === 'object') return Object.fromEntries(Object.entries(v).slice(0, 16).map(([k, x]) => [k, visit(x, depth + 1)]));
    return typeof v === 'string' ? v.slice(0, 300) : v;
  };
  return visit(value, 0);
}
