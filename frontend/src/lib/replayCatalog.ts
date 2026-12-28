import { countWord } from './countWord';

export function replayCount(count: unknown, kind: 'frames' | 'events'): string {
  const forms: [string, string, string] = kind === 'frames'
    ? ['кадр', 'кадра', 'кадров'] : ['событие', 'события', 'событий'];
  if (typeof count !== 'number' || !Number.isInteger(count) || count < 0) return '— ' + forms[2];
  return count + ' ' + countWord(count, ...forms);
}

export function replayParticipants(summary: Record<string, unknown>): string {
  const names = summary.participant_names;
  return Array.isArray(names) ? names.filter(name => typeof name === 'string').join(' · ') : '';
}

export function replayLocation(summary: Record<string, unknown>): string {
  return [summary.lobby_title, summary.competition_title].filter(Boolean).join(' → ');
}
